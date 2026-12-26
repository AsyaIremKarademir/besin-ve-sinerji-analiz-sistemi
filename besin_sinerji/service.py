from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from uuid import uuid4

from besin_sinerji import __version__
from besin_sinerji.analysis import MealAnalysis, analyze_parse, analyze_text
from besin_sinerji.data import meal_repository, profile_repository
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import AnalysisRecord, Meal, MealItem, UserProfile
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all, seed_version, stored_seed_version
from besin_sinerji.nutrition.advice import DailyAdvice, daily_advice
from besin_sinerji.text.parser import MealParse

STATUS_LABELS = {"measured": "ölçülmüş", "estimated": "tahmini", "missing": "eksik"}


@dataclass(frozen=True)
class SavedAnalysis:
    analysis: MealAnalysis
    meal_id: int | None = None

    @property
    def saved(self) -> bool:
        return self.meal_id is not None


@dataclass(frozen=True)
class DayMeal:
    analysis: MealAnalysis
    eaten_at: datetime
    meal_id: int | None = None
    key: str = field(default_factory=lambda: uuid4().hex)

    @property
    def saved(self) -> bool:
        return self.meal_id is not None


@dataclass(frozen=True)
class HistoryEntry:
    meal: Meal
    analysis: AnalysisRecord | None


def is_seeded(conn: sqlite3.Connection) -> bool:
    try:
        return conn.execute("SELECT COUNT(*) FROM Food").fetchone()[0] > 0
    except sqlite3.OperationalError:
        return False


def prepare_database(conn: sqlite3.Connection) -> bool:
    create_schema(conn)
    if is_seeded(conn) and stored_seed_version(conn) == seed_version():
        return False
    seed_all(conn)
    return True


def save_profile(conn: sqlite3.Connection, profile: UserProfile, user_id: int | None = None) -> UserProfile:
    if user_id is None:
        user_id = profile_repository.create_profile(conn, profile)
    else:
        changes = {field: getattr(profile, field) for field in profile_repository.PROFILE_FIELDS}
        profile_repository.update_profile(conn, user_id, **changes)
        profile_repository.set_allergies(conn, user_id, profile.allergies)
        profile_repository.set_conditions(conn, user_id, profile.conditions)
    return profile_repository.get_profile(conn, user_id)


def analyze_meal(conn: sqlite3.Connection, text: str, profile: UserProfile, save: bool = False) -> SavedAnalysis:
    return store_analysis(conn, text, analyze_text(conn, text, profile), profile, save)


def analyze_parsed(conn: sqlite3.Connection, parse: MealParse, profile: UserProfile, save: bool = False) -> SavedAnalysis:
    return store_analysis(conn, parse.raw_text, analyze_parse(conn, parse, profile), profile, save)


def store_analysis(
    conn: sqlite3.Connection,
    text: str,
    analysis: MealAnalysis,
    profile: UserProfile,
    save: bool,
    eaten_at: datetime | None = None,
) -> SavedAnalysis:
    if not save:
        return SavedAnalysis(analysis)
    if profile.user_id is None:
        raise ValueError("Geçmişe kaydetmek için önce profil kaydedilmelidir")
    created_at = None if eaten_at is None else eaten_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    meal_id = meal_repository.create_meal(conn, text, profile.user_id, analysis.parse.meal_time, created_at)
    meal_repository.add_meal_items(conn, meal_id, meal_items(analysis))
    meal_repository.save_analysis(conn, meal_id, analysis.summary(), analysis.triggered_rules(), analysis.text)
    return SavedAnalysis(analysis, meal_id)


def store_day_meal(
    conn: sqlite3.Connection, analysis: MealAnalysis, profile: UserProfile, save: bool, replaced: DayMeal | None = None
) -> SavedAnalysis:
    text = analysis.parse.raw_text
    save = save and bool(analysis.meal.items)
    if replaced is None:
        return store_analysis(conn, text, analysis, profile, save)
    result = store_analysis(conn, text, analysis, profile, save or replaced.saved, replaced.eaten_at)
    if replaced.saved:
        delete_meal(conn, profile.user_id, replaced.meal_id)
    return result


def existing_meals(conn: sqlite3.Connection, meals: Iterable[DayMeal]) -> list[DayMeal]:
    return [m for m in meals if not m.saved or meal_repository.meal_exists(conn, m.meal_id)]


def update_day(meals: list[DayMeal], latest: SavedAnalysis, replaced: DayMeal | None = None) -> DayMeal:
    eaten_at = replaced.eaten_at if replaced else datetime.now().astimezone()
    meal = DayMeal(latest.analysis, eaten_at, latest.meal_id)
    if replaced is not None:
        meals[:] = [m for m in meals if m.key != replaced.key]
    meals.append(meal)
    return meal


def unsaved_items(meals: Iterable[DayMeal]) -> tuple[list[MealItem], int]:
    waiting = [m for m in meals if not m.saved]
    return [i for m in waiting for i in meal_items(m.analysis)], len(waiting)


def nutrient_rows(analysis: MealAnalysis) -> list[dict]:
    rows = []
    for c in analysis.comparison.nutrients.values():
        rows.append(
            {
                "Besin ögesi": c.name,
                "Miktar": None if c.amount is None else round(c.amount, 2),
                "Birim": c.unit,
                "Günlük hedef": None if c.target_amount is None else round(c.target_amount, 2),
                "Hedefe göre %": None if c.percent_of_target is None else round(c.percent_of_target),
                "Veri": "eksik" if c.amount is None else "kısmi" if c.is_partial else STATUS_LABELS.get(c.status, c.status),
            }
        )
    return rows


def breakdown_rows(analysis: MealAnalysis) -> list[dict]:
    items = analysis.meal.items
    labels = [f"{i.label} ({round(i.amount_g):g} g)" for i in items]
    rows = []
    for c in analysis.comparison.nutrients.values():
        if c.amount is None:
            continue
        row = {"Besin ögesi": c.name, "Birim": c.unit}
        for label, item in zip(labels, items):
            value = item.values.get(c.code)
            row[label] = None if value is None else round(value, 2)
        row["Toplam"] = round(c.amount, 2)
        row["Hedefe göre %"] = None if c.percent_of_target is None else round(c.percent_of_target)
        rows.append(row)
    rows.sort(key=lambda r: (r["Hedefe göre %"] is None, -(r["Hedefe göre %"] or 0)))
    return rows


def today() -> str:
    return date.today().isoformat()


def meal_items(analysis: MealAnalysis) -> list[MealItem]:
    return [i.to_meal_item() for i in analysis.parse.items if i.food_id is not None]


def saved_items_on(
    conn: sqlite3.Connection, user_id: int, day: str | None = None, skip_meal: int | None = None
) -> tuple[list[MealItem], int]:
    day = day or today()
    after = meal_repository.reset_point(conn, user_id, day)
    meals = [m for m in meal_repository.list_meals_on(conn, user_id, day) if m.meal_id > after and m.meal_id != skip_meal]
    return [i for m in meals for i in m.items], len(meals)


def reset_day(conn: sqlite3.Connection, user_id: int) -> None:
    meal_repository.reset_day(conn, user_id, today())


def clear_chat(conn: sqlite3.Connection, user_id: int, meals: Iterable[DayMeal]) -> None:
    for meal in existing_meals(conn, meals):
        if meal.saved:
            delete_meal(conn, user_id, meal.meal_id)
    reset_day(conn, user_id)


def day_advice(
    conn: sqlite3.Connection,
    profile: UserProfile,
    extra_items: Iterable[MealItem] = (),
    extra_meals: int = 0,
    skip_meal: int | None = None,
) -> DailyAdvice:
    items: list[MealItem] = []
    count = 0
    if profile.user_id is not None:
        items, count = saved_items_on(conn, profile.user_id, skip_meal=skip_meal)
    return daily_advice(conn, profile, items + list(extra_items), count + extra_meals)


def advice_rows(advice: DailyAdvice) -> list[dict]:
    rows = []
    for c in advice.comparison.nutrients.values():
        if not c.target_amount or c.code == "sodium":
            continue
        rows.append(
            {
                "Besin ögesi": c.name,
                "Bugün": None if c.amount is None else round(c.amount, 2),
                "Birim": c.unit,
                "Günlük hedef": round(c.target_amount, 2),
                "Hedefe göre %": None if c.percent_of_target is None else round(c.percent_of_target),
            }
        )
    rows.sort(key=lambda r: (r["Hedefe göre %"] is None, r["Hedefe göre %"] or 0))
    return rows


def history(conn: sqlite3.Connection, user_id: int, limit: int = 50) -> list[HistoryEntry]:
    return [
        HistoryEntry(meal, meal_repository.get_latest_analysis(conn, meal.meal_id))
        for meal in meal_repository.list_meals(conn, user_id, limit)
    ]


def local_time(timestamp: str) -> str:
    moment = datetime.fromisoformat(timestamp).replace(tzinfo=timezone.utc)
    return moment.astimezone().strftime("%d.%m.%Y %H:%M")


def export_data(conn: sqlite3.Connection, user_id: int) -> dict:
    profile = profile_repository.get_profile(conn, user_id)
    meals = []
    for meal in meal_repository.list_meals(conn, user_id, limit=-1):
        data = asdict(meal)
        data["analyses"] = [asdict(a) for a in meal_repository.get_analyses(conn, meal.meal_id)]
        meals.append(data)
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_version": __version__,
        "profile": asdict(profile),
        "meals": meals,
    }


def export_json(conn: sqlite3.Connection, user_id: int) -> str:
    return json.dumps(export_data(conn, user_id), ensure_ascii=False, indent=2)


def delete_history(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute("DELETE FROM Meal WHERE user_id = ?", (user_id,)).rowcount


def delete_meal(conn: sqlite3.Connection, user_id: int, meal_id: int) -> None:
    meal = meal_repository.get_meal(conn, meal_id)
    if meal.user_id != user_id:
        raise NotFoundError("Öğün", meal_id)
    meal_repository.delete_meal(conn, meal_id)


def delete_user(conn: sqlite3.Connection, user_id: int) -> None:
    profile_repository.delete_profile(conn, user_id)
