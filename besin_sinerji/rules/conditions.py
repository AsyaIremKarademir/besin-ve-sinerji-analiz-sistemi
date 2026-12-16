from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Mapping

from besin_sinerji.data import condition_repository, food_repository
from besin_sinerji.data.models import Condition, ConditionRule, FoodLabelTag, LabelThreshold, UserProfile
from besin_sinerji.nutrition.calculation import ItemNutrients
from besin_sinerji.rules.warning import HealthWarning
from besin_sinerji.text.normalize import fold, normalize_term

PREGNANCY = "pregnancy"
LEVEL_SEVERITY = {"avoid": "high", "limit": "medium", "caution": "low", "favor": "good"}
SUGGESTION_BLOCKING_LEVELS = ("avoid", "limit", "caution")
UNSUGGESTED_NUTRIENTS = {
    "ckd": ("protein", "potassium"),
    "pku": ("protein",),
    "hemochromatosis": ("iron", "vitamin_c"),
    "warfarin": ("vitamin_k",),
    "wilson": ("copper",),
}
MIN_INGREDIENT_SHARE = 0.02
FIBER_SOURCE_GRAMS = 3.0
SALT_PER_SODIUM = 2.5 / 1000
MIN_PORTION_GRAMS = 100.0


def active_codes(profile: UserProfile) -> tuple[str, ...]:
    codes = [c for c in profile.conditions if c != PREGNANCY]
    if profile.life_stage == "pregnant":
        codes.append(PREGNANCY)
    return tuple(codes)


def active_conditions(conn: sqlite3.Connection, profile: UserProfile) -> list[Condition]:
    codes = active_codes(profile)
    if not codes:
        return []
    return [c for c in condition_repository.list_conditions(conn) if c.code in codes]


def unsuggested_nutrients(profile: UserProfile) -> set[str]:
    return {code for c in active_codes(profile) for code in UNSUGGESTED_NUTRIENTS.get(c, ())}


def _mentions(text: str, alias: str) -> bool:
    key = fold(normalize_term(alias))
    if len(key) <= 4:
        return re.search(rf"\b{re.escape(key)}\b", text) is not None
    if key.endswith("k"):
        key = key[:-1] + "[kg]"
    else:
        key = re.escape(key)
    return re.search(rf"\b{key}", text) is not None


def conditions_in_note(conditions: Iterable[Condition], profile: UserProfile) -> list[Condition]:
    text = fold(normalize_term(profile.health_context or ""))
    if not text:
        return []
    active = active_codes(profile)
    return [
        c
        for c in conditions
        if c.code not in active and c.code != PREGNANCY and any(_mentions(text, a) for a in (c.name, *c.aliases))
    ]


def _per_100g(values: Mapping[str, float | None], code: str, grams: float) -> tuple[float, float] | None:
    amount = values.get(code)
    if amount is None or not grams:
        return None
    return amount, amount / grams * 100


def nutrient_hit(
    target: str, values: Mapping[str, float | None], grams: float, thresholds: Mapping[str, LabelThreshold]
) -> bool:
    if target == "fiber_source":
        found = _per_100g(values, "fiber", grams)
        return found is not None and min(found) >= FIBER_SOURCE_GRAMS
    code = target.removesuffix("_high")
    found = _per_100g(values, "sodium" if code == "salt" else code, grams)
    threshold = thresholds.get(code)
    if found is None or threshold is None:
        return False
    amount, density = (v * SALT_PER_SODIUM for v in found) if code == "salt" else found
    if grams > MIN_PORTION_GRAMS and amount > threshold.portion_high_above:
        return True
    return density > threshold.high_above and amount > threshold.low_max


def _tag_certainty(rule: ConditionRule, tags: Mapping[str, FoodLabelTag]) -> tuple[str, str] | None:
    found = [
        tags[t]
        for t in rule.targets
        if t in tags and (rule.level == "avoid" or tags[t].share >= MIN_INGREDIENT_SHARE)
    ]
    if not found:
        return None
    best = min(found, key=lambda t: (t.certainty != "contains", -t.share))
    return best.certainty, best.tag


def _warning(condition: Condition, rule: ConditionRule, foods: list[str]) -> HealthWarning:
    return HealthWarning(
        "condition",
        LEVEL_SEVERITY[rule.level],
        f"{condition.name} ({', '.join(foods)}): {rule.message}",
        tuple(foods),
        condition.code,
        (rule.source_id,),
    )


def _possible_warning(condition: Condition, rule: ConditionRule, names: list[str], foods: list[str]) -> HealthWarning:
    return HealthWarning(
        "condition",
        "medium" if rule.level == "avoid" else "low",
        f"{condition.name} ({', '.join(foods)}): Tarife veya ürüne göre şunu içerebilir: {', '.join(names)}. "
        "Etiketini kontrol et.",
        tuple(foods),
        condition.code,
        (rule.source_id,),
    )


def check_conditions(
    conn: sqlite3.Connection, items: Iterable[ItemNutrients], profile: UserProfile
) -> list[HealthWarning]:
    items = list(items)
    conditions = active_conditions(conn, profile)
    if not items or not conditions:
        return []
    food_tags = condition_repository.get_food_label_tags(conn, [i.food_id for i in items])
    thresholds = condition_repository.list_thresholds(conn)
    tag_names = condition_repository.label_tag_names(conn)
    warnings: list[HealthWarning] = []
    for condition in conditions:
        for rule in condition.rules:
            if rule.level not in LEVEL_SEVERITY:
                continue
            certain: dict[str, None] = {}
            possible: dict[str, str] = {}
            for item in items:
                if rule.target_type == "nutrient":
                    if any(nutrient_hit(t, item.values, item.amount_g, thresholds) for t in rule.targets):
                        certain[item.label] = None
                    continue
                hit = _tag_certainty(rule, food_tags[item.food_id])
                if hit is None:
                    continue
                if hit[0] == "contains":
                    certain[item.label] = None
                else:
                    possible[item.label] = tag_names[hit[1]].lower()
            if certain:
                warnings.append(_warning(condition, rule, list(certain)))
            possible = {food: name for food, name in possible.items() if food not in certain}
            if possible and rule.level != "favor":
                names = list(dict.fromkeys(possible.values()))
                warnings.append(_possible_warning(condition, rule, names, list(possible)))
    return warnings


def restricted_foods(
    conn: sqlite3.Connection, portions: Mapping[int, float], profile: UserProfile
) -> set[int]:
    rules = [r for c in active_conditions(conn, profile) for r in c.rules if r.level in SUGGESTION_BLOCKING_LEVELS]
    if not rules or not portions:
        return set()
    food_tags = condition_repository.get_food_label_tags(conn, portions)
    thresholds = condition_repository.list_thresholds(conn)
    nutrients = food_repository.get_nutrients_for_foods(conn, list(portions))
    blocked: set[int] = set()
    for food_id, grams in portions.items():
        values = {
            code: None if v.amount_per_100g is None else v.amount_per_100g * grams / 100
            for code, v in nutrients.get(food_id, {}).items()
        }
        for rule in rules:
            if rule.target_type == "nutrient":
                hit = any(nutrient_hit(t, values, grams, thresholds) for t in rule.targets)
            else:
                hit = _tag_certainty(rule, food_tags[food_id]) is not None
            if hit:
                blocked.add(food_id)
                break
    return blocked
