from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.data.schema import (
    ACTIVITY_LEVELS,
    AGE_RANGE,
    ALLERGENS,
    ALLERGY_KINDS,
    DIET_PATTERNS,
    GOALS,
    HEALTH_CONTEXT_MAX_LENGTH,
    HEIGHT_CM_RANGE,
    LIFE_STAGES,
    SEXES,
    WEIGHT_KG_RANGE,
)

DISPLAY_NAME_MAX_LENGTH = 50
PREGNANCY_AGE_MAX = 50
BMI_PLAUSIBLE_RANGE = (12.0, 70.0)

SEX_LABELS = {"female": "Kadın", "male": "Erkek"}
LIFE_STAGE_LABELS = {"none": "Yok", "pregnant": "Gebe", "lactating": "Emziren"}
ACTIVITY_LABELS = {
    "sedentary": "Hareketsiz",
    "low_active": "Az hareketli",
    "active": "Hareketli",
    "very_active": "Çok hareketli",
}
ACTIVITY_EXAMPLES = {
    "sedentary": "Günlük işler: yaklaşık 30 dk yürüyüş ve 90 dk hafif-orta ev işi",
    "low_active": "Günlük işlere ek olarak 60–80 dk tempolu yürüyüş (5–7 km/sa)",
    "active": "Günlük işlere ek olarak 30–50 dk yürüyüş, 45 dk orta tempo bisiklet ve 40 dk çiftler tenisi",
    "very_active": "Günlük işlere ek olarak 45 dk bisiklet, 25 dk koşu (10 km/sa) ve 60 dk çiftler tenisi",
}
DIET_LABELS = {
    "omnivore": "Karma (her şey)",
    "vegetarian": "Vejetaryen",
    "vegan": "Vegan",
    "pescatarian": "Pesketaryen",
}
GOAL_LABELS = {"general": "Genel bilgi", "maintain": "Kiloyu korumak", "lose": "Kilo vermek", "gain": "Kilo almak"}


class ProfileValidationError(ValueError):
    def __init__(self, errors: Mapping[str, str]) -> None:
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = dict(errors)


@dataclass(frozen=True)
class ValidationResult:
    profile: UserProfile | None
    errors: dict[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()

    @property
    def is_valid(self) -> bool:
        return self.profile is not None

    def unwrap(self) -> UserProfile:
        if self.profile is None:
            raise ProfileValidationError(self.errors)
        return self.profile


def parse_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(" ", "").replace(",", ".")
        if text.count(".") > 1:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def bmi(weight_kg: float, height_cm: float) -> float:
    meters = height_cm / 100
    return weight_kg / (meters * meters)


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def _choice(raw: Mapping[str, object], key: str, choices: Iterable[str], default: str | None, errors: dict, label: str) -> str | None:
    value = raw.get(key)
    value = default if value in (None, "") else str(value).strip()
    if value is None:
        errors[key] = f"{label} seçilmelidir."
        return None
    if value not in choices:
        errors[key] = f"Geçersiz {label.lower()}: {value!r}."
        return None
    return value


def _ranged(raw: Mapping[str, object], key: str, bounds: tuple[float, float], unit: str, label: str, errors: dict) -> float | None:
    value = raw.get(key)
    if value in (None, ""):
        errors[key] = f"{label} girilmelidir."
        return None
    number = parse_number(value)
    if number is None:
        errors[key] = f"{label} sayı olmalıdır."
        return None
    low, high = bounds
    if not low <= number <= high:
        errors[key] = f"{label} {low:g}–{high:g} {unit} arasında olmalıdır."
        return None
    return number


def _allergies(value: object, errors: dict) -> tuple[Allergy, ...]:
    if value in (None, ""):
        return ()
    if isinstance(value, (str, Allergy, Mapping)):
        value = [value]
    items: list[Allergy] = []
    seen: set[str] = set()
    for entry in value:
        if isinstance(entry, Allergy):
            allergy = entry
        elif isinstance(entry, Mapping):
            allergy = Allergy(str(entry.get("allergen", "")).strip(), str(entry.get("kind") or "allergy"), _text(entry.get("note")))
        else:
            allergy = Allergy(str(entry).strip())
        if allergy.allergen not in ALLERGENS:
            errors["allergies"] = f"Tanınmayan alerjen: {allergy.allergen!r}."
            return ()
        if allergy.kind not in ALLERGY_KINDS:
            errors["allergies"] = f"Geçersiz alerji türü: {allergy.kind!r}."
            return ()
        if allergy.note and len(allergy.note) > 100:
            errors["allergies"] = "Alerji notu en fazla 100 karakter olabilir."
            return ()
        if allergy.allergen in seen:
            continue
        seen.add(allergy.allergen)
        items.append(allergy)
    return tuple(items)


def validate_profile(raw: Mapping[str, object]) -> ValidationResult:
    errors: dict[str, str] = {}
    warnings: list[str] = []

    age_value = raw.get("age")
    age: int | None = None
    if age_value in (None, ""):
        errors["age"] = "Yaş girilmelidir."
    else:
        number = parse_number(age_value)
        if number is None or number != int(number):
            errors["age"] = "Yaş tam sayı olmalıdır."
        elif not AGE_RANGE[0] <= number <= AGE_RANGE[1]:
            errors["age"] = f"Sistem {AGE_RANGE[0]}–{AGE_RANGE[1]} yaş arasındaki yetişkinler için tasarlanmıştır."
        else:
            age = int(number)

    sex = _choice(raw, "sex", SEXES, None, errors, "Cinsiyet")
    life_stage = _choice(raw, "life_stage", LIFE_STAGES, "none", errors, "Gebelik/emzirme durumu")
    activity = _choice(raw, "activity_level", ACTIVITY_LEVELS, None, errors, "Aktivite düzeyi")
    diet = _choice(raw, "diet_pattern", DIET_PATTERNS, "omnivore", errors, "Beslenme biçimi")
    goal = _choice(raw, "goal", GOALS, "general", errors, "Hedef")

    height_value = parse_number(raw.get("height_cm"))
    if height_value is not None and 1.0 <= height_value <= 2.5:
        errors["height_cm"] = "Boy santimetre olarak girilmelidir (ör. 1,65 m yerine 165)."
        height = None
    else:
        height = _ranged(raw, "height_cm", HEIGHT_CM_RANGE, "cm", "Boy", errors)
    weight = _ranged(raw, "weight_kg", WEIGHT_KG_RANGE, "kg", "Kilo", errors)

    display_name = _text(raw.get("display_name"))
    if display_name and len(display_name) > DISPLAY_NAME_MAX_LENGTH:
        errors["display_name"] = f"Ad en fazla {DISPLAY_NAME_MAX_LENGTH} karakter olabilir."
    health_context = _text(raw.get("health_context"))
    if health_context and len(health_context) > HEALTH_CONTEXT_MAX_LENGTH:
        errors["health_context"] = f"Sağlık notu en fazla {HEALTH_CONTEXT_MAX_LENGTH} karakter olabilir."

    allergies = _allergies(raw.get("allergies"), errors)
    conditions = tuple(dict.fromkeys(str(c) for c in raw.get("conditions") or ()))

    if life_stage in ("pregnant", "lactating") and "life_stage" not in errors:
        if sex == "male":
            errors["life_stage"] = "Gebelik ve emzirme yalnızca kadın profilinde seçilebilir."
        elif age is not None and age > PREGNANCY_AGE_MAX:
            errors["life_stage"] = f"Gebelik ve emzirme için referans değerler {PREGNANCY_AGE_MAX} yaşa kadar tanımlıdır."

    if height is not None and weight is not None:
        value = bmi(weight, height)
        if not BMI_PLAUSIBLE_RANGE[0] <= value <= BMI_PLAUSIBLE_RANGE[1]:
            errors["weight_kg"] = "Boy ve kilo birlikte olağan dışı bir değer veriyor; lütfen birimleri kontrol edin."

    if errors:
        return ValidationResult(None, errors, tuple(warnings))

    if life_stage == "pregnant":
        warnings.append(
            "Gebelikte enerji gereksinimi trimestere göre değişir; enerji tahmini yalnızca yaklaşık bilgi verir."
        )
        if goal == "lose":
            warnings.append("Gebelikte kilo verme hedefi için mutlaka hekime danışılmalıdır.")
    if life_stage == "lactating":
        warnings.append("Emzirme döneminde enerji gereksinimi artar; enerji tahmini yalnızca yaklaşık bilgi verir.")
    if health_context:
        warnings.append(
            "Sağlık notu tek başına uyarı üretmez; uyarı almak için sağlık durumunu listeden seç. Sistem tanı veya tedavi önerisi vermez."
        )

    profile = UserProfile(
        age=age,
        sex=sex,
        height_cm=height,
        weight_kg=weight,
        activity_level=activity,
        life_stage=life_stage,
        diet_pattern=diet,
        goal=goal,
        health_context=health_context,
        display_name=display_name,
        allergies=allergies,
        conditions=conditions,
    )
    return ValidationResult(profile, {}, tuple(warnings))
