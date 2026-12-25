from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from besin_sinerji.analysis import MealAnalysis
from besin_sinerji.data import meal_repository
from besin_sinerji.data.models import Meal, MealItem, UserProfile
from besin_sinerji.nutrition.calculation import calculate_meal
from besin_sinerji.nutrition.comparison import compare_meal
from besin_sinerji.profile.energy import estimate_energy
from besin_sinerji.service import DayMeal

MEAL_SLOTS = ("breakfast", "lunch", "dinner", "snack")
SLOT_LABELS = {"breakfast": "Kahvaltı", "lunch": "Öğle", "dinner": "Akşam", "snack": "Ara öğün"}
DAY_NAMES = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
SKIPPED_NUTRIENTS = ("carbohydrate", "fat", "sodium")


@dataclass(frozen=True)
class LoggedFood:
    label: str
    amount_g: float | None


@dataclass(frozen=True)
class LoggedMeal:
    day: str
    clock: str
    slot: str
    text: str
    foods: tuple[LoggedFood, ...]
    kcal: float | None
    items: tuple[MealItem, ...]
    meal_id: int | None = None

    @property
    def saved(self) -> bool:
        return self.meal_id is not None


@dataclass(frozen=True)
class WeekDay:
    day: date
    slots: dict[str, tuple[LoggedMeal, ...]]

    @property
    def name(self) -> str:
        return DAY_NAMES[self.day.weekday()]

    @property
    def kcal(self) -> float:
        return sum(m.kcal or 0 for meals in self.slots.values() for m in meals)

    @property
    def meal_count(self) -> int:
        return sum(len(meals) for meals in self.slots.values())


@dataclass(frozen=True)
class WeekNutrient:
    code: str
    name: str
    unit: str
    total: float
    daily_average: float
    target: float
    percent: float
    is_partial: bool


@dataclass(frozen=True)
class WeekReport:
    start: date
    days: tuple[WeekDay, ...]
    nutrients: tuple[WeekNutrient, ...]
    kcal_total: float
    kcal_range: tuple[float, float] | None

    @property
    def end(self) -> date:
        return self.start + timedelta(days=6)

    @property
    def logged_days(self) -> int:
        return sum(1 for d in self.days if d.meal_count)

    @property
    def meal_count(self) -> int:
        return sum(d.meal_count for d in self.days)

    @property
    def kcal_average(self) -> float:
        return self.kcal_total / self.logged_days if self.logged_days else 0.0


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def week_label(start: date, today: date) -> str:
    text = f"{start.strftime('%d.%m.%Y')} – {(start + timedelta(days=6)).strftime('%d.%m.%Y')}"
    current = week_start(today)
    if start == current:
        return f"Bu hafta ({text})"
    if start == current - timedelta(days=7):
        return f"Geçen hafta ({text})"
    return text


def week_options(conn: sqlite3.Connection, user_id: int, today: date) -> list[date]:
    starts = {date.fromisoformat(d) for d in meal_repository.week_starts(conn, user_id)}
    return sorted(starts | {week_start(today)}, reverse=True)


def meal_slot(meal_time: str, hour: int) -> str:
    if meal_time in MEAL_SLOTS:
        return meal_time
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 15:
        return "lunch"
    if 18 <= hour < 23:
        return "dinner"
    return "snack"


def _local(timestamp: str) -> datetime:
    return datetime.fromisoformat(timestamp).replace(tzinfo=timezone.utc).astimezone()


def from_saved(meal: Meal, summary: dict | None) -> LoggedMeal:
    moment = _local(meal.created_at)
    energy = (summary or {}).get("energy") or {}
    return LoggedMeal(
        day=moment.date().isoformat(),
        clock=moment.strftime("%H:%M"),
        slot=meal_slot(meal.meal_time, moment.hour),
        text=meal.raw_text,
        foods=tuple(LoggedFood(i.food_name or i.matched_text, i.amount_g) for i in meal.items),
        kcal=energy.get("kcal"),
        items=meal.items,
        meal_id=meal.meal_id,
    )


def from_analysis(analysis: MealAnalysis, text: str, moment: datetime | None = None) -> LoggedMeal:
    moment = moment or datetime.now().astimezone()
    parsed = [i for i in analysis.parse.items if i.food_id is not None]
    energy = analysis.comparison.energy
    return LoggedMeal(
        day=moment.date().isoformat(),
        clock=moment.strftime("%H:%M"),
        slot=meal_slot(analysis.parse.meal_time, moment.hour),
        text=text,
        foods=tuple(LoggedFood(i.food_name or i.written, i.amount_g) for i in parsed),
        kcal=None if energy is None else energy.kcal,
        items=tuple(i.to_meal_item() for i in parsed),
    )


def unsaved_log(meals: Iterable[DayMeal]) -> list[LoggedMeal]:
    return [from_analysis(m.analysis, m.analysis.parse.raw_text, m.eaten_at) for m in meals if not m.saved]


def saved_meals(conn: sqlite3.Connection, user_id: int, first: date, last: date) -> list[LoggedMeal]:
    meals = meal_repository.list_meals_between(conn, user_id, first.isoformat(), last.isoformat())
    result = []
    for meal in meals:
        analysis = meal_repository.get_latest_analysis(conn, meal.meal_id)
        result.append(from_saved(meal, None if analysis is None else analysis.nutrient_summary))
    return result


def day_meals(
    conn: sqlite3.Connection, user_id: int, day: date, unsaved: Iterable[LoggedMeal] = ()
) -> list[LoggedMeal]:
    after = meal_repository.reset_point(conn, user_id, day.isoformat())
    return [m for m in saved_meals(conn, user_id, day, day) if (m.meal_id or 0) > after] + list(unsaved)


def by_slot(meals: Iterable[LoggedMeal]) -> dict[str, tuple[LoggedMeal, ...]]:
    ordered = sorted(meals, key=lambda m: m.clock)
    return {slot: tuple(m for m in ordered if m.slot == slot) for slot in MEAL_SLOTS}


def week_report(
    conn: sqlite3.Connection, profile: UserProfile, start: date, meals: Iterable[LoggedMeal]
) -> WeekReport:
    start = week_start(start)
    dates = [start + timedelta(days=n) for n in range(7)]
    keys = {d.isoformat() for d in dates}
    inside = [m for m in meals if m.day in keys]
    days = tuple(WeekDay(d, by_slot(m for m in inside if m.day == d.isoformat())) for d in dates)
    logged = sum(1 for d in days if d.meal_count)

    totals = calculate_meal(conn, [i for m in inside for i in m.items])
    comparison = compare_meal(conn, totals, profile, estimate_energy(profile), scope="day")
    nutrients = []
    for c in comparison.nutrients.values():
        if c.code in SKIPPED_NUTRIENTS or not c.target_amount:
            continue
        total = c.amount or 0.0
        average = total / logged if logged else 0.0
        nutrients.append(
            WeekNutrient(
                c.code, c.name, c.unit, total, average, c.target_amount, average / c.target_amount * 100, c.is_partial
            )
        )
    energy = comparison.energy
    return WeekReport(
        start=start,
        days=days,
        nutrients=tuple(nutrients),
        kcal_total=sum(d.kcal for d in days),
        kcal_range=None if energy is None else (energy.kcal_min, energy.kcal_max),
    )
