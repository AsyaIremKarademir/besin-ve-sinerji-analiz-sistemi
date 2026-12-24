from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from besin_sinerji.analysis import MealAnalysis
from besin_sinerji.nutrition.advice import DailyAdvice, FoodSuggestion
from besin_sinerji.nutrition.calculation import MealNutrients
from besin_sinerji.nutrition.comparison import EnergyComparison, NutrientComparison
from besin_sinerji.response.format import amount, capitalize, join, number, pct
from besin_sinerji.response.generator import contributions
from besin_sinerji.rules.engine import RuleMatch

COMPONENT_LABELS = {
    "nonheme_iron": "bitkisel demir",
    "heme_iron": "hayvansal demir",
    "vitamin_c": "C vitamini",
    "vitamin_d": "D vitamini",
    "polyphenol": "polifenol",
    "phytate": "fitat",
    "oxalate": "oksalat",
    "calcium": "kalsiyum",
    "zinc": "çinko",
    "copper": "bakır",
    "curcumin": "kurkumin",
    "piperine": "piperin",
    "fat": "yağ",
}
DISCLAIMER = (
    "Bu uygulama genel beslenme bilgisi verir; tanı veya tedavi önerisi değildir. "
    "Sağlık durumunla ilgili kararlar için hekimine veya diyetisyenine danış."
)
LINK_LABELS = {"supportive": "destekler", "reducing": "azaltır", "conditional": "koşullu"}
CARD_NUTRIENTS = 8
MAIN_SOURCE_SHARE = 0.25
HIDDEN_DAY_NUTRIENTS = ("carbohydrate", "fat")
HIDDEN_TOP_NUTRIENTS = ("sodium", "carbohydrate", "fat")


def ranked(nutrients: Iterable[NutrientComparison]) -> list[NutrientComparison]:
    return sorted(nutrients, key=lambda c: (c.percent_of_target is None, -(c.percent_of_target or 0)))


def top_nutrients(nutrients: Iterable[NutrientComparison]) -> list[NutrientComparison]:
    return [c for c in ranked(nutrients) if c.percent_of_target is not None and c.code not in HIDDEN_TOP_NUTRIENTS][
        :CARD_NUTRIENTS
    ]


def nutrient_view(c: NutrientComparison) -> dict:
    limit = c.code == "sodium" and c.percent_of_upper is not None
    percent = c.percent_of_upper if limit else c.percent_of_target
    name = f"{c.name}, üst sınır" if limit else c.name
    if c.amount is None:
        return {"name": name, "value": "veri yok", "percent": None, "percent_text": "–", "tone": "", "missing": True}
    tone = "warn" if limit else "full" if percent is not None and percent >= 100 else ""
    return {
        "name": name,
        "value": amount(c.amount, c.unit) + ("*" if c.is_partial else ""),
        "percent": percent,
        "percent_text": "–" if percent is None else pct(percent),
        "tone": tone,
        "missing": False,
    }


def has_partial(nutrients: Iterable[NutrientComparison]) -> bool:
    return any(c.is_partial for c in nutrients)


def pair_foods(match: RuleMatch, component: str, meal: MealNutrients) -> list[str]:
    if component in match.tag_foods:
        return list(match.tag_foods[component])
    found = contributions(meal, component)
    return [label for label, value in found if value >= found[0][1] * MAIN_SOURCE_SHARE]


def pair_side(foods: list[str], component: str, same: bool) -> tuple[str, str]:
    label = COMPONENT_LABELS.get(component, component)
    names = capitalize(join(foods))
    return (capitalize(label), names) if same or not foods else (names, label)


def pair_sides(match: RuleMatch, meal: MealNutrients) -> tuple[tuple[str, str], tuple[str, str]]:
    rule = match.rule
    first, second = (pair_foods(match, c, meal) for c in (rule.component_a, rule.component_b))
    same = sorted(first) == sorted(second)
    return pair_side(first, rule.component_a, same), pair_side(second, rule.component_b, same)


def rule_texts(matches: Iterable[RuleMatch]) -> list[str]:
    return [" ".join(t for t in (m.rule.effect_text, m.rule.suggestion_text) if t) for m in matches]


def split_warnings(warnings: Iterable[Mapping], extra: Sequence[str] = ()) -> tuple[list[str], list[str]]:
    alerts: list[str] = []
    hints: list[str] = []
    for w in warnings:
        cites = ", ".join(str(i) for i in w.get("source_ids") or ())
        text = w["message"] + (f" (kaynak {cites})" if cites else "")
        (hints if w["kind"] == "condition" and w["severity"] == "low" else alerts).append(text)
    return [*alerts, *extra], hints


def day_nutrients(advice: DailyAdvice) -> list[NutrientComparison]:
    return [
        c
        for c in advice.comparison.nutrients.values()
        if c.code not in HIDDEN_DAY_NUTRIENTS and not (c.target_amount is None and c.percent_of_upper is None)
    ]


def gauge_state(energy: EnergyComparison, left: tuple[float, float] | None) -> str:
    kcal = energy.kcal or 0
    if kcal > energy.kcal_max:
        return "Tahmini ihtiyacını aştın."
    if left is not None and left[0] > 0:
        return f"İhtiyaç aralığına girmek için en az {number(left[0], 0)} kcal kaldı."
    return "Tahmini ihtiyaç aralığındasın."


def suggestion_cover(s: FoodSuggestion) -> str:
    return "eksiğin tamamı" if s.covers_remaining else f"hedefin {pct(s.percent_of_target)} kadarı"


def day_note_lines(advice: DailyAdvice) -> list[str]:
    lines = []
    if advice.met:
        lines.append(f"Bugün hedefini karşıladığın besin ögeleri: {join(list(advice.met))}.")
    return lines + list(advice.notes)


def fallback_text(text: str, analysis: MealAnalysis) -> str:
    parts = [text.split("\n\n", 1)[0]] if text.startswith("_") else []
    for key in ("clarify", "estimates"):
        section = analysis.response.section(key)
        if section is not None:
            parts += [f"**{section.title}**", "\n".join(f"- {line}" for line in section.lines)]
    return "\n\n".join(parts) or "Yazdıklarını şöyle hesapladım:"


def details_text(analysis: MealAnalysis) -> str:
    response = analysis.response
    notes = response.section("notes")
    parts = ["\n".join(f"- {line}" for line in notes.lines)] if notes else []
    if response.sources:
        parts.append("**Kaynaklar**\n" + "\n".join(f"- {s.citation}" for s in response.sources))
    return "\n\n".join(parts)
