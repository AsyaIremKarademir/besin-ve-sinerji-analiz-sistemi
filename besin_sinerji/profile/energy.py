from __future__ import annotations

from dataclasses import dataclass

from besin_sinerji.data.models import UserProfile

MIFFLIN_SOURCE_ID = 3
PAL_SOURCE_ID = 16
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


def estimate_energy(profile: UserProfile) -> EnergyEstimate:
    if profile.activity_level not in PAL_RANGES:
        raise ValueError(f"Geçersiz aktivite düzeyi: {profile.activity_level!r}")
    bmr = mifflin_st_jeor(profile.weight_kg, profile.height_cm, profile.age, profile.sex)
    pal_min, pal_max = PAL_RANGES[profile.activity_level]
    notes = [
        "Bazal metabolizma Mifflin–St Jeor denklemiyle tahmin edildi; ölçülmüş bir değer değildir.",
        "Aktivite aralığı Health Canada/NASEM fiziksel aktivite düzeyi (PAL) kategorilerinden alındı.",
        "Hedefe göre kalori artırma veya azaltma yapılmadı; bunun için diyetisyene danışılmalıdır.",
    ]
    if profile.life_stage == "pregnant":
        notes.append("Gebeliğin 2. ve 3. trimesterinde gereksinim bu aralığın üzerindedir; değer eksik tahmin edilebilir.")
    if profile.life_stage == "lactating":
        notes.append("Emzirme döneminde gereksinim bu aralığın üzerindedir; değer eksik tahmin edilebilir.")
    return EnergyEstimate(
        bmr_kcal=round(bmr, 1),
        pal_min=pal_min,
        pal_max=pal_max,
        kcal_min=round(bmr * pal_min),
        kcal_max=round(bmr * pal_max),
        notes=tuple(notes),
    )
