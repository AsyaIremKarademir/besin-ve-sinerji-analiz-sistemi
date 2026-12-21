from __future__ import annotations

from besin_sinerji.nutrition.advice import DailyAdvice, FoodSuggestion, NutrientGap
from besin_sinerji.response.format import amount, join, number, pct

TITLE = "Sonraki öğünlerin için öneriler"


def gap_line(gap: NutrientGap) -> str:
    line = (
        f"**{gap.name}:** bugün {amount(gap.amount, gap.unit)} aldın, günlük hedefin {amount(gap.target, gap.unit)} "
        f"({pct(gap.percent_of_target)}); {amount(gap.remaining, gap.unit)} daha alman gerekiyor."
    )
    if gap.is_partial:
        line += " Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir."
    return line


def half_portion(s: FoodSuggestion) -> str:
    unit = s.portion.label.split(" ", 1)[-1]
    energy = "" if s.kcal is None else f", {number(s.kcal / 2, 0)} kcal"
    return (
        f"Yarım {unit} ({number(s.portion.grams / 2, 0)} g{energy}): "
        f"{amount(s.amount / 2, s.unit)}, hedefin {pct(s.percent_of_target / 2)} kadarı"
    )


def suggestion_text(s: FoodSuggestion) -> str:
    text = f"**{s.name}** ({s.portion.label}, {number(s.portion.grams, 0)} g): {amount(s.amount, s.unit)}"
    text += ", kalan ihtiyacının tamamı" if s.covers_remaining else f", günlük hedefe göre {pct(s.percent_of_target)}"
    if s.kcal is not None:
        text += f", {number(s.kcal, 0)} kcal"
    text += f"; yarım {s.portion.label.split(' ', 1)[-1]} yersen {amount(s.amount / 2, s.unit)}"
    if s.also_covers:
        text += f"; ayrıca {join(list(s.also_covers))} katkısı var"
    if s.estimated:
        text += " (tahmini değer)"
    return text


def advice_lines(advice: DailyAdvice) -> list[str]:
    lines: list[str] = []
    for gap in advice.gaps:
        foods = advice.suggestions.get(gap.code)
        if foods is None:
            continue
        line = gap_line(gap)
        if foods:
            line += " Şunlar iyi seçenek olur:" + "".join(f"\n    - {suggestion_text(s)}" for s in foods)
        else:
            line += " Profiline uygun, bu açığı kapatacak bir gıda bulamadım."
        lines.append(line)
    left = advice.energy_left
    if advice.over_energy:
        lines.append("Bugünkü enerji alımın tahmini ihtiyacını aştı; önerilerden düşük kalorili olanları seçebilirsin.")
    elif left is not None and advice.meal_count:
        lines.append(f"Bugün için yaklaşık {number(left[0], 0)}–{number(left[1], 0)} kcal enerji alanın kaldı.")
    if advice.met:
        lines.append(f"**Günlük hedefi karşılanan besin ögeleri:** {join(list(advice.met))}.")
    return lines + list(advice.notes)


def advice_text(advice: DailyAdvice) -> str:
    lines = advice_lines(advice)
    if not advice.suggestions:
        return f"**{TITLE}**\n- Bugün için takip edilen bütün besin ögelerinde günlük hedefine ulaştın."
    return f"**{TITLE}**\n" + "\n".join(f"- {line}" for line in lines)
