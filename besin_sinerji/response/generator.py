from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from besin_sinerji.data import rule_repository
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import Source
from besin_sinerji.nutrition.calculation import MealNutrients
from besin_sinerji.nutrition.comparison import MealComparison, NutrientComparison
from besin_sinerji.profile.energy import EnergyEstimate
from besin_sinerji.response.format import (
    EVIDENCE_LABELS,
    MACRO_LABELS,
    MEAL_TIME_LABELS,
    PORTION_LABELS,
    POSITION_LABELS,
    amount,
    capitalize,
    join,
    number,
    pct,
)
from besin_sinerji.rules.checks import CheckResult
from besin_sinerji.rules.engine import RuleEvaluation, RuleMatch
from besin_sinerji.text.estimate import MEASURED
from besin_sinerji.text.parser import MealParse

SEVERITY_MARKS = {"high": "Önemli", "medium": "Dikkat", "low": "Bilgi"}
GOOD_SOURCE_PERCENT = 20.0
EXCLUDED_NOTE_PREFIX = "Miktarını yazmadığın için"


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Response:
    intro: str
    sections: tuple[Section, ...]
    sources: tuple[Source, ...]

    def section(self, key: str) -> Section | None:
        return next((s for s in self.sections if s.key == key), None)

    def to_text(self) -> str:
        parts = [self.intro]
        for section in self.sections:
            parts.append(f"**{section.title}**\n" + "\n".join(f"- {line}" for line in section.lines))
        if self.sources:
            parts.append("**Kaynaklar**\n" + "\n".join(f"- {s.citation}" for s in self.sources))
        return "\n\n".join(parts)


def _cite(source_ids: Iterable[int]) -> str:
    ids = sorted(set(source_ids))
    return f" [{', '.join(str(i) for i in ids)}]" if ids else ""


def describe_items(meal: MealNutrients, parse: MealParse | None) -> list[str]:
    statuses = {}
    if parse is not None:
        statuses = {i.display_name: i.portion_status for i in parse.items if i.food_id is not None}
    described = []
    for item in meal.items:
        label = PORTION_LABELS.get(statuses.get(item.label, "given"), PORTION_LABELS["given"])
        described.append(f"{item.label} ({number(item.amount_g, 0)} g, {label})")
    return described


def intro_text(meal: MealNutrients, parse: MealParse | None) -> str:
    if not meal.items:
        return "Yazdığın öğünde miktarıyla birlikte hesaplayabileceğim bir gıda bulamadım."
    when = MEAL_TIME_LABELS.get(parse.meal_time if parse else "unknown", "Öğün")
    return f"{when} için şunları hesapladım: {join(describe_items(meal, parse))}. Toplam {number(meal.total_g, 0)} g."


def alert_lines(checks: CheckResult | None, rules: RuleEvaluation | None) -> list[str]:
    lines = []
    if checks is not None:
        lines += [f"{SEVERITY_MARKS[w.severity]}: {w.message}{_cite(w.source_ids)}" for w in checks.warnings]
    if rules is not None:
        lines += [rule_line(m) for m in rules.by_direction("caution")]
    return lines


def clarification_lines(parse: MealParse | None) -> list[str]:
    return list(parse.warnings) if parse is not None else []


def estimate_lines(parse: MealParse | None) -> list[str]:
    if parse is None:
        return []
    counted = [i for i in parse.items if i.food_id is not None and i.amount_g is not None]
    lines = [capitalize(e) for e in parse.estimates]
    recipes = list(
        dict.fromkeys(
            f"{i.food_name} ({', '.join(i.ingredients)} dahil)" if i.ingredients else i.food_name
            for i in counted
            if i.value_basis != MEASURED
        )
    )
    measured = list(dict.fromkeys(i.food_name for i in counted if i.value_basis == MEASURED))
    if recipes:
        lines.append(f"Besin değeri ölçüm değil, tarif ya da içerik hesabına dayanan tahmin: {join(recipes)}.")
    if lines and measured:
        lines.append(f"Besin değeri ölçülmüş kaynak verisi (USDA/TürKomp): {join(measured)}.")
    return lines


def energy_line(comparison: MealComparison, energy: EnergyEstimate | None) -> str | None:
    e = comparison.energy
    if e is None or e.kcal is None:
        return None
    line = (
        f"Enerji: {amount(e.kcal, 'kcal')}; günlük tahmini ihtiyacın "
        f"{number(e.kcal_min, 0)}–{number(e.kcal_max, 0)} kcal, bu öğün orta noktaya göre {pct(e.percent_of_mid)}."
    )
    if e.is_partial:
        line += " Bazı gıdalarda enerji verisi eksik olduğundan gerçek değer daha yüksek olabilir."
    return line + (_cite(energy.source_ids) if energy else "")


def macro_lines(comparison: MealComparison) -> list[str]:
    lines = []
    for m in comparison.macros:
        line = f"{MACRO_LABELS[m.code]}: enerjideki payı {pct(m.percent_of_energy)}"
        if m.position is not None:
            line += f" ({POSITION_LABELS[m.position]}: {pct(m.amdr_min)}–{pct(m.amdr_max)})"
        lines.append(line)
    return lines


def contributions(meal: MealNutrients | None, code: str) -> list[tuple[str, float]]:
    if meal is None:
        return []
    found = [(i.label, i.values.get(code)) for i in meal.items]
    found = [(label, value) for label, value in found if value is not None and round(value, 2) > 0]
    return sorted(found, key=lambda pair: -pair[1])


def nutrient_line(c: NutrientComparison, meal: MealNutrients | None = None) -> str:
    line = f"{c.name}: {amount(c.amount, c.unit)}"
    if c.percent_of_target is not None:
        line += f" (günlük hedefe göre {pct(c.percent_of_target)})"
    sources = contributions(meal, c.code)
    if sources:
        line += " — kaynakları: " + ", ".join(f"{label} {amount(value, c.unit)}" for label, value in sources)
    if c.is_partial:
        line += f"; {join(c.missing_items)} için veri yok, gerçek değer daha yüksek olabilir"
    return line


def nutrient_lines(comparison: MealComparison, meal: MealNutrients | None = None) -> tuple[list[str], list[str]]:
    known = [c for c in comparison.nutrients.values() if c.amount is not None]
    known.sort(key=lambda c: (c.percent_of_target is None, -(c.percent_of_target or 0)))
    lines = [nutrient_line(c, meal) for c in known]
    missing = [c.name for c in comparison.nutrients.values() if c.amount is None]
    return lines, missing


def highlight_line(comparison: MealComparison) -> str | None:
    good = [
        c.name
        for c in comparison.nutrients.values()
        if c.percent_of_target is not None and c.percent_of_target >= GOOD_SOURCE_PERCENT and c.code != "sodium"
    ]
    if not good:
        return None
    return f"Günlük hedefe göre {pct(GOOD_SOURCE_PERCENT)} ve üzeri katkı sağlanan besin ögeleri: {join(good)}."


def rule_line(match: RuleMatch) -> str:
    rule = match.rule
    trigger = [join(match.foods)] if match.foods else []
    trigger += [f"{n.name}: {amount(n.amount, n.unit)}" for n in match.nutrients]
    head = rule.type_label
    if trigger:
        head += f" ({'; '.join(trigger)})"
    parts = [f"{head}: {rule.effect_text}"]
    if rule.suggestion_text:
        parts.append(f"Öneri: {rule.suggestion_text}")
    if rule.limitation_text:
        parts.append(f"Sınırlılık: {rule.limitation_text}")
    evidence = EVIDENCE_LABELS.get(rule.evidence_level, rule.evidence_level)
    return " ".join(parts) + f" ({capitalize(evidence)}, {rule.rule_id}){_cite(rule.source_ids)}"


def note_lines(comparison: MealComparison, parse: MealParse | None) -> list[str]:
    notes = list(comparison.notes)
    if parse is not None and parse.warnings:
        notes = [n for n in notes if not n.startswith(EXCLUDED_NOTE_PREFIX)]
    return notes


def _collect_sources(conn: sqlite3.Connection, ids: Iterable[int]) -> tuple[Source, ...]:
    sources = []
    for source_id in sorted(set(ids)):
        try:
            sources.append(rule_repository.get_source(conn, source_id))
        except NotFoundError:
            continue
    return tuple(sources)


def build_response(
    conn: sqlite3.Connection,
    meal: MealNutrients,
    comparison: MealComparison,
    rules: RuleEvaluation | None = None,
    checks: CheckResult | None = None,
    energy: EnergyEstimate | None = None,
    parse: MealParse | None = None,
) -> Response:
    sections: list[Section] = []
    source_ids: set[int] = set()

    def add(key: str, title: str, lines: list[str]) -> None:
        lines = [line for line in lines if line]
        if lines:
            sections.append(Section(key, title, tuple(lines)))

    add("alerts", "Dikkat edilmesi gerekenler", alert_lines(checks, rules if meal.items else None))
    add("clarify", "Netleştirmem gerekenler", clarification_lines(parse))
    if not meal.items:
        return Response(intro_text(meal, parse), tuple(sections), ())
    nutrients, missing = nutrient_lines(comparison, meal)
    summary = [energy_line(comparison, energy), highlight_line(comparison)] + macro_lines(comparison)
    add("summary", "Besin özeti", summary)
    if nutrients:
        if missing:
            nutrients.append(f"Veri bulunmayan besin ögeleri: {join(missing)}.")
        add("nutrients", "Besin ögeleri", nutrients)
    add("estimates", "Tahmini hesapladıklarım", estimate_lines(parse))
    if energy is not None and comparison.energy is not None:
        source_ids.update(energy.source_ids)
    for c in comparison.nutrients.values():
        if c.amount is not None:
            source_ids.update(c.source_ids)

    if checks is not None:
        source_ids.update(i for w in (*checks.warnings, *checks.favors) for i in w.source_ids)
    if rules is not None:
        reducing = [rule_line(m) for m in rules.by_direction("reducing") + rules.by_direction("conditional")]
        supportive = [rule_line(m) for m in rules.by_direction("supportive")]
        context = [rule_line(m) for m in rules.by_direction("context")]
        if checks is not None:
            context += [f"{w.message}{_cite(w.source_ids)}" for w in checks.favors]
        add("reducing", "Emilimi azaltabilecek birliktelikler", reducing)
        add("supportive", "Destekleyici birliktelikler", supportive)
        add("context", "Profiline özel notlar", context)
        for m in rules.matches:
            source_ids.update(m.rule.source_ids)

    add("notes", "Notlar", note_lines(comparison, parse))
    return Response(intro_text(meal, parse), tuple(sections), _collect_sources(conn, source_ids))
