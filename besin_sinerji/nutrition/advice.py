from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from besin_sinerji.data import food_repository
from besin_sinerji.data.models import MealItem, UserProfile
from besin_sinerji.nutrition.calculation import MealNutrients, calculate_meal
from besin_sinerji.nutrition.comparison import MealComparison, NutrientComparison, compare_meal
from besin_sinerji.profile.energy import estimate_energy
from besin_sinerji.rules.checks import diet_conflicts
from besin_sinerji.rules.conditions import active_codes, restricted_foods, unsuggested_nutrients

SKIPPED_NUTRIENTS = ("energy", "sodium", "carbohydrate")
SKIPPED_CATEGORIES = ("baharat", "yag", "tatli", "diger")
PORTION_PRIORITY = (
    "porsiyon",
    "kase",
    "tabak",
    "su bardağı",
    "çorba kasesi",
    "adet",
    "dilim",
    "avuç",
    "kutu",
    "fincan",
    "kupa",
    "demet",
    "yemek kaşığı",
)
RAW_MARKERS = ("(kuru)", "(çiğ)")
RAW_SUFFIXES = (" un", " unu", " nişastası")
RAW_NAMES = ("çiğ yumurta", "çiğ mantı", "irmik", "antep bulguru", "osmancık pirinç", "tarhana", "böreklik yufka")
FULL_PERCENT = 100.0
MIN_COVERAGE = 0.15
SCORE_STEP = 0.1
OTHER_GAP_WEIGHT = 0.25
KCAL_WEIGHT = 0.001
MAX_GAPS = 4
PER_GAP = 3


@dataclass(frozen=True)
class NutrientGap:
    code: str
    name: str
    unit: str
    amount: float
    target: float
    remaining: float
    percent_of_target: float
    is_partial: bool


@dataclass(frozen=True)
class Portion:
    label: str
    grams: float


@dataclass(frozen=True)
class FoodSuggestion:
    food_id: int
    name: str
    portion: Portion
    nutrient_code: str
    amount: float
    unit: str
    percent_of_target: float
    covers_remaining: bool
    kcal: float | None
    estimated: bool
    also_covers: tuple[str, ...] = ()


@dataclass(frozen=True)
class DailyAdvice:
    meal_count: int
    day: MealNutrients
    comparison: MealComparison
    gaps: tuple[NutrientGap, ...]
    suggestions: dict[str, tuple[FoodSuggestion, ...]]
    met: tuple[str, ...]
    unknown: tuple[str, ...]
    notes: tuple[str, ...]

    @property
    def energy_left(self) -> tuple[float, float] | None:
        e = self.comparison.energy
        if e is None or e.kcal is None:
            return None
        return max(e.kcal_min - e.kcal, 0.0), max(e.kcal_max - e.kcal, 0.0)

    @property
    def over_energy(self) -> bool:
        e = self.comparison.energy
        return e is not None and e.kcal is not None and e.kcal > e.kcal_max


def find_gaps(comparison: MealComparison) -> tuple[list[NutrientGap], list[str], list[str]]:
    gaps: list[NutrientGap] = []
    met: list[str] = []
    unknown: list[str] = []
    for c in comparison.nutrients.values():
        if c.code in SKIPPED_NUTRIENTS or not c.target_amount:
            continue
        amount = 0.0 if c.amount is None and not c.missing_items else c.amount
        if amount is None:
            unknown.append(c.name)
            continue
        share = amount / c.target_amount * 100
        if share >= FULL_PERCENT:
            met.append(c.name)
            continue
        gaps.append(
            NutrientGap(
                c.code,
                c.name,
                c.unit,
                round(amount, 3),
                c.target_amount,
                round(c.target_amount - amount, 3),
                round(share, 1),
                c.is_partial,
            )
        )
    gaps.sort(key=lambda g: g.percent_of_target)
    return gaps, met, unknown


def pick_portion(portions: Mapping[str, float]) -> Portion | None:
    for unit in PORTION_PRIORITY:
        if unit in portions:
            return Portion(f"1 {unit}", portions[unit])
    return None


def is_raw_ingredient(name: str) -> bool:
    return name in RAW_NAMES or any(m in name for m in RAW_MARKERS) or name.endswith(RAW_SUFFIXES)


def blocked_foods(conn: sqlite3.Connection, food_ids: Iterable[int], profile: UserProfile) -> set[int]:
    ids = list(food_ids)
    blocked = diet_conflicts(conn, ids, profile.diet_pattern)
    avoided = {a.allergen for a in profile.allergies}
    if avoided:
        for food_id, allergens in food_repository.get_allergens_for_foods(conn, ids).items():
            if avoided & set(allergens):
                blocked.add(food_id)
    return blocked


def _value(values: Mapping, code: str, grams: float) -> float | None:
    value = values.get(code)
    if value is None or value.amount_per_100g is None:
        return None
    return value.amount_per_100g * grams / 100


def _exceeds_upper(values: Mapping, grams: float, nutrients: Mapping[str, NutrientComparison]) -> bool:
    for c in nutrients.values():
        if c.upper_amount is None:
            continue
        extra = _value(values, c.code, grams)
        if extra and (c.amount or 0) + extra > c.upper_amount:
            return True
    return False


def suggest_foods(
    conn: sqlite3.Connection,
    profile: UserProfile,
    comparison: MealComparison,
    gaps: list[NutrientGap],
    per_gap: int = PER_GAP,
) -> dict[str, tuple[FoodSuggestion, ...]]:
    portions = food_repository.all_portions(conn)
    servings = {food_id: pick_portion(units) for food_id, units in portions.items()}
    foods = [
        f
        for f in food_repository.list_foods(conn)
        if f.category not in SKIPPED_CATEGORIES and servings.get(f.food_id) and not is_raw_ingredient(f.name)
    ]
    blocked = blocked_foods(conn, [f.food_id for f in foods], profile)
    blocked |= restricted_foods(conn, {f.food_id: servings[f.food_id].grams for f in foods}, profile)
    foods = [f for f in foods if f.food_id not in blocked]
    values = food_repository.get_nutrients_for_foods(conn, [f.food_id for f in foods])
    used: set[int] = set()
    result: dict[str, tuple[FoodSuggestion, ...]] = {}
    for gap in gaps:
        ranked = []
        for food in foods:
            if food.food_id in used:
                continue
            food_values = values.get(food.food_id, {})
            portion = servings[food.food_id]
            amount = _value(food_values, gap.code, portion.grams)
            if not amount:
                continue
            coverage = min(amount / gap.remaining, 1.0)
            if coverage < MIN_COVERAGE or _exceeds_upper(food_values, portion.grams, comparison.nutrients):
                continue
            others = []
            other_score = 0.0
            for other in gaps:
                if other.code == gap.code:
                    continue
                extra = _value(food_values, other.code, portion.grams)
                if extra:
                    share = min(extra / other.remaining, 1.0)
                    other_score += share
                    if share >= MIN_COVERAGE:
                        others.append(other.name)
            kcal = _value(food_values, "energy", portion.grams)
            score = coverage + OTHER_GAP_WEIGHT * other_score - KCAL_WEIGHT * (kcal or 0)
            key = (-round(score / SCORE_STEP), kcal if kcal is not None else float("inf"), food.name)
            suggestion = FoodSuggestion(
                food.food_id,
                food.name,
                portion,
                gap.code,
                round(amount, 3),
                gap.unit,
                round(amount / gap.target * 100, 1),
                amount >= gap.remaining,
                None if kcal is None else round(kcal, 1),
                food_values[gap.code].status == "estimated",
                tuple(others),
            )
            ranked.append((key, suggestion))
        ranked.sort(key=lambda pair: pair[0])
        chosen = tuple(s for _, s in ranked[:per_gap])
        used.update(s.food_id for s in chosen)
        result[gap.code] = chosen
    return result


def daily_advice(
    conn: sqlite3.Connection,
    profile: UserProfile,
    items: Iterable[MealItem],
    meal_count: int,
    max_gaps: int = MAX_GAPS,
    per_gap: int = PER_GAP,
) -> DailyAdvice:
    day = calculate_meal(conn, items)
    comparison = compare_meal(conn, day, profile, estimate_energy(profile), scope="day")
    gaps, met, unknown = find_gaps(comparison)
    withheld = unsuggested_nutrients(profile)
    focus = [g for g in gaps if g.code not in withheld][:max_gaps]
    notes = [
        "Öneriler veri tabanındaki gıdaların bir porsiyonundaki gerçek besin değerlerine göre seçildi; "
        "alerji, intolerans ve beslenme biçimine uymayan gıdalar ile günlük üst sınırı aşacak seçenekler çıkarıldı.",
    ]
    if active_codes(profile):
        notes.append("Sağlık durumun için dikkat gerektiren gıdalar da önerilerden çıkarıldı.")
    if withheld:
        names = [comparison.nutrients[c].name for c in sorted(withheld) if c in comparison.nutrients]
        notes.append(f"{', '.join(names)} alımını sağlık durumuna göre hekimin belirlemeli; bunlar için gıda önermiyorum.")
    if any(g.is_partial for g in focus):
        notes.append("Bazı gıdalarda veri eksik olduğu için gerçek alımın biraz daha yüksek olabilir.")
    if day.excluded_items:
        notes.append("Miktarı bilinmediği için günlük toplama katılmayanlar: " + ", ".join(day.excluded_items) + ".")
    return DailyAdvice(
        meal_count,
        day,
        comparison,
        tuple(gaps),
        suggest_foods(conn, profile, comparison, focus, per_gap),
        tuple(met),
        tuple(unknown),
        tuple(notes),
    )
