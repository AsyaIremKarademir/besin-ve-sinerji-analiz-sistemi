from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from besin_sinerji.data import food_repository
from besin_sinerji.data.models import UserProfile
from besin_sinerji.nutrition.calculation import ItemNutrients
from besin_sinerji.nutrition.comparison import MealComparison
from besin_sinerji.rules.conditions import check_conditions
from besin_sinerji.rules.warning import HealthWarning

ALLERGEN_LABELS = {
    "gluten": "gluten",
    "milk": "süt proteini",
    "lactose": "laktoz",
    "egg": "yumurta",
    "peanut": "yer fıstığı",
    "tree_nut": "sert kabuklu yemiş",
    "soy": "soya",
    "fish": "balık",
    "shellfish": "kabuklu deniz ürünü",
    "sesame": "susam",
    "mustard": "hardal",
    "celery": "kereviz",
    "sulfite": "sülfit",
}
SEAFOOD = ("fish", "shellfish")
ANIMAL_PRODUCTS = ("milk", "egg")
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class CheckResult:
    warnings: tuple[HealthWarning, ...]
    favors: tuple[HealthWarning, ...] = ()

    @property
    def has_high(self) -> bool:
        return any(w.severity == "high" for w in self.warnings)


def check_allergies(
    conn: sqlite3.Connection, items: Iterable[ItemNutrients], profile: UserProfile
) -> list[HealthWarning]:
    items = list(items)
    if not profile.allergies or not items:
        return []
    kinds = {a.allergen: a.kind for a in profile.allergies}
    found = food_repository.get_allergens_for_foods(conn, [i.food_id for i in items])
    hits: dict[tuple[str, str], list[str]] = {}
    for item in items:
        for allergen, certainty in found.get(item.food_id, {}).items():
            if allergen in kinds:
                labels = hits.setdefault((allergen, certainty), [])
                if item.label not in labels:
                    labels.append(item.label)
    warnings: list[HealthWarning] = []
    for (allergen, certainty), labels in sorted(hits.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        label = ALLERGEN_LABELS[allergen]
        word = "alerjin" if kinds[allergen] == "allergy" else "intoleransın"
        foods = ", ".join(labels)
        if certainty == "contains":
            message = f"{foods} {label} içeriyor; profilinde {label} {word} kayıtlı."
            severity = "high" if kinds[allergen] == "allergy" else "medium"
        else:
            message = f"{foods} tarife veya ürüne göre {label} içerebilir; profilinde {label} {word} kayıtlı."
            severity = "medium"
        warnings.append(HealthWarning("allergy", severity, message, tuple(labels), allergen))
    return warnings


def diet_conflicts(conn: sqlite3.Connection, food_ids: Iterable[int], diet_pattern: str) -> set[int]:
    ids = sorted(set(food_ids))
    if diet_pattern == "omnivore" or not ids:
        return set()
    tags = food_repository.get_tags_for_foods(conn, ids)
    allergens = food_repository.get_allergens_for_foods(conn, ids)
    found: set[int] = set()
    for food_id in ids:
        food_allergens = {a for a, c in allergens.get(food_id, {}).items() if c == "contains"}
        is_seafood = bool(food_allergens & set(SEAFOOD))
        has_meat = "heme_iron" in tags.get(food_id, set()) and not is_seafood
        if diet_pattern == "pescatarian":
            conflict = has_meat
        elif diet_pattern == "vegetarian":
            conflict = has_meat or is_seafood
        else:
            conflict = has_meat or is_seafood or bool(food_allergens & set(ANIMAL_PRODUCTS))
        if conflict:
            found.add(food_id)
    return found


def check_diet_pattern(
    conn: sqlite3.Connection, items: Iterable[ItemNutrients], profile: UserProfile
) -> list[HealthWarning]:
    items = list(items)
    if profile.diet_pattern == "omnivore" or not items:
        return []
    blocked = diet_conflicts(conn, [i.food_id for i in items], profile.diet_pattern)
    conflicts: list[str] = []
    for item in items:
        if item.food_id in blocked and item.label not in conflicts:
            conflicts.append(item.label)
    if not conflicts:
        return []
    diet = {"vegetarian": "vejetaryen", "vegan": "vegan", "pescatarian": "pesketaryen"}[profile.diet_pattern]
    message = (
        f"Profilinde {diet} beslenme seçili, ancak {', '.join(conflicts)} hayvansal kaynaklı içerik barındırıyor. "
        "Öğünü yanlış eşleştirdiysem düzeltebilirsin."
    )
    return [HealthWarning("diet", "low", message, tuple(conflicts), profile.diet_pattern)]


def check_upper_limits(comparison: MealComparison) -> list[HealthWarning]:
    warnings: list[HealthWarning] = []
    for c in comparison.nutrients.values():
        if "above_ul" not in c.flags and "above_cdrr" not in c.flags:
            continue
        limit = "tolere edilebilir üst alım düzeyini (UL)" if c.upper_type == "UL" else "kronik hastalık riski azaltma düzeyini (CDRR)"
        message = (
            f"{c.name} miktarı ({c.amount:g} {c.unit}) günlük {limit} aşıyor "
            f"({c.upper_amount:g} {c.unit}, %{c.percent_of_upper:g})."
        )
        severity = "medium" if c.upper_type == "UL" else "low"
        warnings.append(HealthWarning("upper_limit", severity, message, (), c.code))
    return warnings


def run_checks(
    conn: sqlite3.Connection,
    items: Iterable[ItemNutrients],
    profile: UserProfile,
    comparison: MealComparison | None = None,
) -> CheckResult:
    items = list(items)
    warnings = check_allergies(conn, items, profile) + check_diet_pattern(conn, items, profile)
    if comparison is not None:
        warnings += check_upper_limits(comparison)
    found = check_conditions(conn, items, profile)
    warnings += [w for w in found if w.severity != "good"]
    warnings.sort(key=lambda w: SEVERITY_ORDER[w.severity])
    return CheckResult(tuple(warnings), tuple(w for w in found if w.severity == "good"))
