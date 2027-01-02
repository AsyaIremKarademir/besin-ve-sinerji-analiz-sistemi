from __future__ import annotations

from dataclasses import dataclass

from besin_sinerji.data.models import UserProfile
from besin_sinerji.profile.validation import bmi

MIFFLIN_SOURCE_ID = 3
PAL_SOURCE_ID = 16
LOSE_SOURCE_ID = 54
GAIN_SOURCE_ID = 55
LOSE_KCAL = 500
GAIN_KCAL = (300, 500)
LOSE_FLOORS = {"female": (1200, 1500), "male": (1500, 1800)}
UNDERWEIGHT_BMI = 18.5
SEX_CONSTANTS = {"male": 5.0, "female": -161.0}
PAL_RANGES = {
    "sedentary": (1.00, 1.53),
    "low_active": (1.53, 1.68),
    "active": (1.68, 1.85),
    "very_active": (1.85, 2.50),
}


@dataclass(frozen=True)
class EnergyEstimate:
    bmr_kcal: float
    pal_min: float
    pal_max: float
    kcal_min: float
    kcal_max: float
    notes: tuple[str, ...]
    source_ids: tuple[int, ...] = (MIFFLIN_SOURCE_ID, PAL_SOURCE_ID)
    status: str = "estimated"

    @property
    def kcal_mid(self) -> float:
        return round((self.kcal_min + self.kcal_max) / 2)


def mifflin_st_jeor(weight_kg: float, height_cm: float, age: int, sex: str) -> float:
    if sex not in SEX_CONSTANTS:
        raise ValueError(f"Geçersiz cinsiyet: {sex!r}")
    if weight_kg <= 0 or height_cm <= 0 or age <= 0:
        raise ValueError("Kilo, boy ve yaş sıfırdan büyük olmalı")
    return 10 * weight_kg + 6.25 * height_cm - 5 * age + SEX_CONSTANTS[sex]


def _thousands(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def _goal_range(profile: UserProfile, low: int, high: int) -> tuple[int, int, str, tuple[int, ...]]:
    need = f"Kilonu korumak için tahmini ihtiyacın {_thousands(low)}–{_thousands(high)} kcal"
    if profile.goal not in ("lose", "gain"):
        return low, high, "Bu aralık şu anki kilonu korumak için gereken tahmini enerjidir.", ()
    if profile.life_stage != "none":
        return low, high, "Gebelik ve emzirme döneminde kilo hedefine göre kalori değiştirilmedi; hekimine danış.", ()
    if profile.goal == "gain":
        less, more = GAIN_KCAL
        note = f"{need}; kilo alma hedefin için günde {less}–{more} kcal eklendi [{GAIN_SOURCE_ID}]."
        return low + less, high + more, note, (GAIN_SOURCE_ID,)
    if bmi(profile.weight_kg, profile.height_cm) < UNDERWEIGHT_BMI:
        return low, high, "Boyuna göre kilon düşük olduğu için kalori azaltılmadı; kilo vermeden önce diyetisyene danış.", ()
    floor_low, floor_high = LOSE_FLOORS[profile.sex]
    note = (
        f"{need}; kilo verme hedefin için günde {LOSE_KCAL} kcal'ye kadar azaltıldı, "
        f"{_thousands(floor_low)}–{_thousands(floor_high)} kcal aralığının altına inilmedi [{LOSE_SOURCE_ID}]."
    )
    return (
        max(low - LOSE_KCAL, min(low, floor_low)),
        max(high - LOSE_KCAL, min(high, floor_high)),
        note,
        (LOSE_SOURCE_ID,),
    )


def estimate_energy(profile: UserProfile) -> EnergyEstimate:
    if profile.activity_level not in PAL_RANGES:
        raise ValueError(f"Geçersiz aktivite düzeyi: {profile.activity_level!r}")
    bmr = mifflin_st_jeor(profile.weight_kg, profile.height_cm, profile.age, profile.sex)
    pal_min, pal_max = PAL_RANGES[profile.activity_level]
    kcal_min, kcal_max, goal_note, goal_sources = _goal_range(profile, round(bmr * pal_min), round(bmr * pal_max))
    notes = [
        "Bazal metabolizma Mifflin–St Jeor denklemiyle tahmin edildi; ölçülmüş bir değer değildir.",
        "Aktivite aralığı Health Canada/NASEM fiziksel aktivite düzeyi (PAL) kategorilerinden alındı.",
        goal_note,
        "Kişisel bir beslenme planı için diyetisyene danışılmalıdır.",
    ]
    if goal_sources and profile.conditions:
        notes.append("Seçtiğin sağlık durumu varken kalorini değiştirmeden önce hekimine veya diyetisyenine danış.")
    if profile.life_stage == "pregnant":
        notes.append("Gebeliğin 2. ve 3. trimesterinde gereksinim bu aralığın üzerindedir; değer eksik tahmin edilebilir.")
    if profile.life_stage == "lactating":
        notes.append("Emzirme döneminde gereksinim bu aralığın üzerindedir; değer eksik tahmin edilebilir.")
    return EnergyEstimate(
        bmr_kcal=round(bmr, 1),
        pal_min=pal_min,
        pal_max=pal_max,
        kcal_min=kcal_min,
        kcal_max=kcal_max,
        notes=tuple(notes),
        source_ids=(MIFFLIN_SOURCE_ID, PAL_SOURCE_ID, *goal_sources),
    )
