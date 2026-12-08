from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from dataclasses import asdict, dataclass

from besin_sinerji.data import reference_repository
from besin_sinerji.data.models import NutrientReference, UserProfile
from besin_sinerji.nutrition.calculation import MealNutrients, NutrientTotal
from besin_sinerji.profile.energy import EnergyEstimate

TARGET_TYPES = ("RDA", "AI")
UPPER_TYPES = ("UL", "CDRR")
MACRO_KCAL_PER_G = {"protein": 4.0, "carbohydrate": 4.0, "fat": 9.0}
VEGETARIAN_IRON_FACTOR = 1.8
PLANT_BASED_DIETS = ("vegetarian", "vegan")


@dataclass(frozen=True)
class NutrientComparison:
    code: str
    name: str
    unit: str
    amount: float | None
    status: str
    is_partial: bool
    missing_items: tuple[str, ...]
    target_type: str | None = None
    target_amount: float | None = None
    percent_of_target: float | None = None
    upper_type: str | None = None
    upper_amount: float | None = None
    percent_of_upper: float | None = None
    flags: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    source_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class MacroShare:
    code: str
    kcal: float
    percent_of_energy: float
    amdr_min: float | None
    amdr_max: float | None
    position: str | None


@dataclass(frozen=True)
class EnergyComparison:
    kcal: float | None
    is_partial: bool
    kcal_min: float
    kcal_max: float
    percent_of_mid: float | None


@dataclass(frozen=True)
class MealComparison:
    scope: str
    nutrients: dict[str, NutrientComparison]
    macros: tuple[MacroShare, ...]
    energy: EnergyComparison | None
    excluded_items: tuple[str, ...]
    notes: tuple[str, ...]

    def flagged(self, flag: str) -> list[NutrientComparison]:
        return [c for c in self.nutrients.values() if flag in c.flags]


def percent(amount: float | None, reference: float | None) -> float | None:
    if amount is None or not reference:
        return None
    return round(amount / reference * 100, 1)


def compare_nutrient(
    total: NutrientTotal,
    references: Mapping[str, NutrientReference],
    profile: UserProfile,
) -> NutrientComparison:
    notes: list[str] = []
    flags: list[str] = []
    sources: set[int] = set()
    target_type = target_amount = None
    for ref_type in TARGET_TYPES:
        if ref_type in references:
            ref = references[ref_type]
            target_type, target_amount = ref_type, ref.amount
            sources.add(ref.source_id)
            if ref.note:
                notes.append(ref.note)
            break
    if total.code == "protein" and "RDA_PER_KG" in references:
        ref = references["RDA_PER_KG"]
        target_type, target_amount = "RDA_PER_KG", round(ref.amount * profile.weight_kg, 1)
        sources.add(ref.source_id)
        notes.append(f"Protein hedefi vücut ağırlığına göre hesaplandı ({ref.amount:g} g/kg).")
    if total.code == "iron" and target_amount is not None and profile.diet_pattern in PLANT_BASED_DIETS:
        target_amount = round(target_amount * VEGETARIAN_IRON_FACTOR, 1)
        notes.append("Bitkisel ağırlıklı beslenme nedeniyle demir hedefi 1,8 katına çıkarıldı.")
    upper_type = upper_amount = None
    for ref_type in UPPER_TYPES:
        if ref_type not in references:
            continue
        ref = references[ref_type]
        if ref.applies_to != "total_intake":
            notes.append(_upper_scope_note(ref))
            continue
        upper_type, upper_amount = ref_type, ref.amount
        sources.add(ref.source_id)
        if ref.note and ref.note not in notes:
            notes.append(ref.note)
        break
    percent_target = percent(total.amount, target_amount)
    percent_upper = percent(total.amount, upper_amount)
    if total.amount is None:
        flags.append("missing")
    elif total.is_partial:
        flags.append("partial")
    if percent_upper is not None and percent_upper > 100:
        flags.append("above_cdrr" if upper_type == "CDRR" else "above_ul")
    return NutrientComparison(
        code=total.code,
        name=total.name,
        unit=total.unit,
        amount=total.amount,
        status=total.status,
        is_partial=total.is_partial,
        missing_items=total.missing_items,
        target_type=target_type,
        target_amount=target_amount,
        percent_of_target=percent_target,
        upper_type=upper_type,
        upper_amount=upper_amount,
        percent_of_upper=percent_upper,
        flags=tuple(flags),
        notes=tuple(notes),
        source_ids=tuple(sorted(sources)),
    )


def macro_shares(totals: Mapping[str, NutrientTotal], references: Mapping[str, Mapping[str, NutrientReference]]) -> tuple[MacroShare, ...]:
    kcal = {code: totals[code].amount * factor for code, factor in MACRO_KCAL_PER_G.items() if code in totals and totals[code].amount is not None}
    if len(kcal) < len(MACRO_KCAL_PER_G) or sum(kcal.values()) <= 0:
        return ()
    energy = sum(kcal.values())
    shares: list[MacroShare] = []
    for code, value in kcal.items():
        share = round(value / energy * 100, 1)
        refs = references.get(code, {})
        low = refs["AMDR_MIN"].amount if "AMDR_MIN" in refs else None
        high = refs["AMDR_MAX"].amount if "AMDR_MAX" in refs else None
        position = None
        if low is not None and high is not None:
            position = "below" if share < low else "above" if share > high else "within"
        shares.append(MacroShare(code, round(value, 1), share, low, high, position))
    return tuple(shares)


def compare_energy(total: NutrientTotal | None, estimate: EnergyEstimate | None) -> EnergyComparison | None:
    if estimate is None or total is None:
        return None
    return EnergyComparison(
        kcal=total.amount,
        is_partial=total.is_partial,
        kcal_min=estimate.kcal_min,
        kcal_max=estimate.kcal_max,
        percent_of_mid=percent(total.amount, estimate.kcal_mid),
    )


def compare_meal(
    conn: sqlite3.Connection,
    meal: MealNutrients,
    profile: UserProfile,
    energy: EnergyEstimate | None = None,
    scope: str = "meal",
) -> MealComparison:
    if scope not in ("meal", "day"):
        raise ValueError(f"Geçersiz kapsam: {scope!r}")
    references = reference_repository.get_references(conn, profile.sex, profile.age, profile.life_stage)
    nutrients = {
        code: compare_nutrient(total, references.get(code, {}), profile)
        for code, total in meal.totals.items()
        if code != "energy"
    }
    notes = [
        "Referans değerler günlük alım içindir; tek öğün bu değerlerin bir kısmını karşılar."
        if scope == "meal"
        else "Günlük toplam, kaydedilen öğünlerden hesaplandı.",
        "Değerler tahmini porsiyonlara ve gıda kompozisyon verilerine dayanır; tıbbi değerlendirme yerine geçmez.",
    ]
    if meal.excluded_items:
        notes.append(
            "Miktarını yazmadığın için hesaba katılmayanlar: "
            + ", ".join(meal.excluded_items)
            + ". Miktarı eklersen sonuç yeniden hesaplanır."
        )
    return MealComparison(
        scope=scope,
        nutrients=nutrients,
        macros=macro_shares(meal.totals, references),
        energy=compare_energy(meal.totals.get("energy"), energy),
        excluded_items=meal.excluded_items,
        notes=tuple(notes),
    )


def summary_dict(meal: MealNutrients, comparison: MealComparison) -> dict:
    return {
        "scope": comparison.scope,
        "total_g": meal.total_g,
        "items": [{"food_id": i.food_id, "label": i.label, "amount_g": i.amount_g} for i in meal.items],
        "excluded_items": list(meal.excluded_items),
        "nutrients": {code: _plain(asdict(c)) for code, c in comparison.nutrients.items()},
        "energy": None if comparison.energy is None else asdict(comparison.energy),
        "macros": [asdict(m) for m in comparison.macros],
        "notes": list(comparison.notes),
    }


def _plain(value: dict) -> dict:
    return {k: list(v) if isinstance(v, tuple) else v for k, v in value.items()}


def _upper_scope_note(ref: NutrientReference) -> str:
    scope = "takviye ve ilaç kaynaklı alım" if ref.applies_to == "supplement_only" else "hazır (preformed) form"
    return f"Üst sınır ({ref.ref_type}) yalnızca {scope} için geçerli olduğundan besinle karşılaştırılmadı."
