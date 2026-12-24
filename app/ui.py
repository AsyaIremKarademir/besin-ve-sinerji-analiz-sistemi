from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from html import escape

from besin_sinerji.analysis import MealAnalysis
from besin_sinerji.data.models import Condition, Source
from besin_sinerji.evaluation import Summary
from besin_sinerji.nutrition.advice import DailyAdvice, FoodSuggestion, NutrientGap
from besin_sinerji.nutrition.calculation import MealNutrients
from besin_sinerji.nutrition.comparison import EnergyComparison, MacroShare, NutrientComparison
from besin_sinerji.profile.energy import EnergyEstimate
from besin_sinerji.response.format import (
    EVIDENCE_LABELS,
    MACRO_LABELS,
    MEAL_TIME_LABELS,
    POSITION_LABELS,
    amount,
    capitalize,
    join,
    number,
    pct,
)
from besin_sinerji.response.advice import half_portion
from besin_sinerji.response.view import (
    LINK_LABELS,
    day_nutrients,
    day_note_lines,
    gauge_state,
    has_partial,
    nutrient_view,
    pair_sides,
    rule_texts,
    split_warnings,
    suggestion_cover,
    top_nutrients,
)
from besin_sinerji.rules.engine import RuleMatch
from besin_sinerji.weekly import MEAL_SLOTS, SLOT_LABELS, LoggedFood, LoggedMeal, WeekReport
from besin_sinerji.rules.label import CAUTION, EXPLAINED, OK, STATUS_LABELS, UNKNOWN, UNSPECIFIED, UNSUITABLE, VERDICT_TEXTS, LabelAnalysis, LabelFinding


def title(text: str, sub: str = "") -> str:
    note = f"<p>{escape(sub)}</p>" if sub else ""
    return f'<header class="bs-title"><h1>{escape(text)}</h1>{note}</header>'


def heading(text: str, sub: str = "") -> str:
    note = f"<p>{escape(sub)}</p>" if sub else ""
    return f'<div class="bs-heading"><h2>{escape(text)}</h2>{note}</div>'


def footer(text: str) -> str:
    return f'<footer class="bs-footer">{escape(text)}</footer>'


def meter(percent: float | None, tone: str = "") -> str:
    width = 0 if percent is None else max(0.0, min(percent, 100.0))
    return f'<span class="bs-meter {tone}"><i style="width:{width:.1f}%"></i></span>'


def nutrient_row(c: NutrientComparison) -> str:
    view = nutrient_view(c)
    name = escape(view["name"])
    if view["missing"]:
        return f'<div class="bs-row is-missing"><b>{name}</b><span>veri yok</span>{meter(None)}<em>–</em></div>'
    return (
        f'<div class="bs-row"><b>{name}</b><span>{escape(view["value"])}</span>'
        f'{meter(view["percent"], view["tone"])}<em>{view["percent_text"]}</em></div>'
    )


def macro_bar(macros: Sequence[MacroShare], detailed: bool = False) -> str:
    if not macros:
        return ""
    parts = "".join(f'<i class="{m.code}" style="flex-grow:{m.percent_of_energy:.1f}"></i>' for m in macros)
    labels = ""
    for m in macros:
        note = f"<small>{POSITION_LABELS[m.position]}</small>" if detailed and m.position else ""
        labels += f'<span class="{m.code}"><b>{MACRO_LABELS[m.code]} {pct(m.percent_of_energy)}</b>{note}</span>'
    return f'<div class="bs-macros"><div class="bar">{parts}</div><div class="names">{labels}</div></div>'


def _side(side: tuple[str, str]) -> str:
    main, note = side
    return f"<div><b>{escape(main)}</b><small>{escape(note)}</small></div>"


def pair(match: RuleMatch, meal: MealNutrients) -> str:
    rule = match.rule
    first, second = pair_sides(match, meal)
    text = escape(rule.effect_text)
    if rule.suggestion_text:
        text += f" {escape(rule.suggestion_text)}"
    evidence = capitalize(EVIDENCE_LABELS.get(rule.evidence_level, rule.evidence_level))
    cites = ", ".join(str(i) for i in sorted(rule.source_ids))
    return (
        f'<div class="bs-pair {rule.direction}"><div class="ends">{_side(first)}'
        f'<span class="link">{LINK_LABELS.get(rule.direction, "")}</span>{_side(second)}</div>'
        f"<p>{text} <small>{escape(evidence)}, kaynak {escape(cites)}</small></p></div>"
    )


def _alert_block(alerts: Sequence[str]) -> str:
    if not alerts:
        return ""
    return '<div class="bs-alert"><h4>Dikkat</h4>' + "".join(f"<p>{escape(capitalize(a))}</p>" for a in alerts) + "</div>"


def _hint_block(hints: Sequence[str]) -> str:
    if not hints:
        return ""
    lines = "".join(f"<p>{escape(capitalize(h))}</p>" for h in hints)
    return f'<div class="bs-hint"><h4>Göz önünde bulundur</h4>{lines}</div>'


def _warning_blocks(warnings: Iterable[Mapping], extra: Sequence[str] = ()) -> str:
    alerts, hints = split_warnings(warnings, extra)
    return _alert_block(alerts) + _hint_block(hints)


def _top_nutrients(nutrients: Iterable[NutrientComparison]) -> str:
    top = top_nutrients(nutrients)
    if not top:
        return ""
    return (
        "<h4>En çok katkı sağladığı besin ögeleri<span>günlük hedefe göre</span></h4>"
        f'<div class="bs-cols">{"".join(nutrient_row(c) for c in top)}</div>{partial_note(top)}'
    )


def partial_note(nutrients: Iterable[NutrientComparison]) -> str:
    if not has_partial(nutrients):
        return ""
    return '<p class="fine">* Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.</p>'


def ring(percent: float) -> str:
    filled = max(0.0, min(percent, 100.0))
    return f'<span class="dial" style="--p:{filled:.1f}"><b>{pct(percent)}</b></span>'


def _card(meal_time: str, count: int, total_g: float, energy: EnergyComparison | None, body: str) -> str:
    when = MEAL_TIME_LABELS.get(meal_time, "Öğün")
    figure = share = ""
    if energy is not None and energy.kcal is not None:
        figure = f"<strong>{number(energy.kcal, 0)}<small>kcal</small></strong>"
    if energy is not None and energy.percent_of_mid is not None:
        share = f", günlük ihtiyacının yaklaşık {pct(energy.percent_of_mid)} kadarı"
        figure = f'<div class="bs-ring">{ring(energy.percent_of_mid)}{figure}</div>'
    return (
        f'<article class="bs-card"><div class="head"><div><h3>{escape(when)}</h3>'
        f"<p>{count} gıda, {number(total_g, 0)} g{share}</p></div>{figure}</div>{body}</article>"
    )


def meal_card(analysis: MealAnalysis) -> str:
    meal, comparison, rules = analysis.meal, analysis.comparison, analysis.rules
    statuses = {i.display_name: i.portion_status for i in analysis.parse.items if i.food_id is not None}
    kcal = comparison.energy.kcal if comparison.energy else None
    foods = ""
    for item in meal.items:
        value = item.values.get("energy")
        approx = "≈ " if statuses.get(item.label) == "estimated" else ""
        part = value / kcal * 100 if value is not None and kcal else None
        energy_text = "veri yok" if value is None else f"{number(value, 0)} kcal"
        foods += (
            f'<div class="bs-row food"><b>{escape(capitalize(item.label))}</b><span>{approx}{number(item.amount_g, 0)} g</span>'
            f'{meter(part, "food")}<em>{energy_text}</em></div>'
        )
    warnings = _warning_blocks(map(asdict, analysis.checks.warnings), rule_texts(rules.by_direction("caution")))
    pairs = "".join(pair(m, meal) for d in LINK_LABELS for m in rules.by_direction(d))
    favors = [w.message for w in analysis.checks.favors]
    context = "".join(f"<p>{escape(t)}</p>" for t in [*rule_texts(rules.by_direction("context")), *favors])
    body = warnings + f'<div class="foods">{foods}</div>' + macro_bar(comparison.macros)
    body += _top_nutrients(comparison.nutrients.values())
    body += f"<h4>Tabağındaki eşleşmeler</h4>{pairs}" if pairs else ""
    body += f"<h4>Profiline özel</h4>{context}" if context else ""
    return _card(analysis.parse.meal_time, len(meal.items), meal.total_g, comparison.energy, body)


def saved_card(summary: Mapping, meal_time: str) -> str:
    items = summary["items"]
    if not items:
        return ""
    energy = EnergyComparison(**summary["energy"]) if summary.get("energy") else None
    foods = "".join(
        f'<div class="bs-row plain"><b>{escape(capitalize(i["label"]))}</b><span>{number(i["amount_g"], 0)} g</span></div>'
        for i in items
    )
    body = _warning_blocks(summary.get("warnings", []))
    body += f'<div class="bs-cols">{foods}</div>' + macro_bar([MacroShare(**m) for m in summary.get("macros", [])])
    body += _top_nutrients(NutrientComparison(**c) for c in summary["nutrients"].values())
    return _card(meal_time, len(items), summary["total_g"], energy, body)


def day_label(advice: DailyAdvice, full: bool = False) -> str:
    energy = advice.comparison.energy
    kcal = energy.kcal if energy and advice.meal_count else 0
    need = f"{number(energy.kcal_min, 0)}–{number(energy.kcal_max, 0)} kcal" if energy else "–"
    meals = f"{advice.meal_count} öğün" if advice.meal_count else "Henüz öğün yok"
    rows = ""
    shown = []
    for c in day_nutrients(advice):
        if advice.meal_count:
            shown.append(c)
            rows += nutrient_row(c)
        else:
            rows += f'<div class="bs-row"><b>{escape(c.name)}</b><span></span>{meter(0)}<em>%0</em></div>'
    note = partial_note(shown)
    figure = f"<strong>{number(kcal or 0, 0)}</strong>"
    if energy is not None and advice.meal_count and energy.percent_of_mid is not None:
        figure = f'<div class="bs-ring">{ring(energy.percent_of_mid)}{figure}</div>'
    energy_html = f'<div class="energy"><div><b>Enerji</b><small>günlük ihtiyaç {need}</small></div>{figure}</div>'
    return (
        f'<aside class="bs-label{" full" if full else ""}"><h3>Besin değerleri</h3><p class="serving"><span>Bugün</span><span>{meals}</span></p>'
        f'{"" if full else energy_html}<p class="col">Günlük hedefe göre</p>{rows}{note}</aside>'
    )


def energy_gauge(energy: EnergyComparison, left: tuple[float, float] | None, macros: Sequence[MacroShare]) -> str:
    kcal = energy.kcal or 0
    top = max(energy.kcal_max * 1.12, kcal * 1.05)
    start, end, now = (v / top * 100 for v in (energy.kcal_min, energy.kcal_max, kcal))
    state = gauge_state(energy, left)
    return (
        f'<section class="bs-gauge"><div class="say"><strong>{number(kcal, 0)}<small>kcal</small></strong><p>{state}</p></div>'
        f'<div class="plot"><div class="track"><i class="need" style="left:{start:.1f}%;width:{end - start:.1f}%"></i>'
        f'<i class="now" style="width:{now:.1f}%"></i></div><div class="scale"><span style="right:{100 - end:.1f}%">'
        f'ihtiyaç {number(energy.kcal_min, 0)}–{number(energy.kcal_max, 0)} kcal</span></div>{macro_bar(macros, detailed=True)}</div></section>'
    )


def _suggestion(s: FoodSuggestion) -> str:
    cover = suggestion_cover(s)
    energy = "" if s.kcal is None else f", {number(s.kcal, 0)} kcal"
    extra = f"<small>{escape(half_portion(s))}</small>"
    extra += f"<small>Ayrıca {escape(join(list(s.also_covers)))}</small>" if s.also_covers else ""
    mark = " (tahmini)" if s.estimated else ""
    return (
        f"<li><b>{escape(capitalize(s.name))}</b><span>{escape(s.portion.label)}, {number(s.portion.grams, 0)} g{energy}</span>"
        f'{meter(s.percent_of_target, "good")}<span class="gain">{escape(amount(s.amount, s.unit))}{mark}, {cover}</span>{extra}</li>'
    )


def gap_block(gap: NutrientGap, foods: Sequence[FoodSuggestion]) -> str:
    body = "".join(_suggestion(s) for s in foods)
    body = f"<ul>{body}</ul>" if body else "<p>Profiline uygun, bu açığı kapatacak bir gıda bulamadım.</p>"
    partial = " Bazı gıdalarda veri eksik." if gap.is_partial else ""
    return (
        f'<section class="bs-gap"><div class="top"><h3>{escape(gap.name)}</h3>'
        f"<p>{escape(amount(gap.amount, gap.unit))} aldın, {escape(amount(gap.remaining, gap.unit))} eksik.{partial}</p>"
        f'<div class="bs-ring">{ring(gap.percent_of_target)}</div></div>{body}</section>'
    )


def suggestion_blocks(advice: DailyAdvice) -> str:
    return "".join(gap_block(g, advice.suggestions[g.code]) for g in advice.gaps if g.code in advice.suggestions)


def day_notes(advice: DailyAdvice) -> str:
    lines = day_note_lines(advice)
    return '<div class="bs-notes">' + "".join(f"<p>{escape(line)}</p>" for line in lines) + "</div>"


def energy_panel(estimate: EnergyEstimate) -> str:
    return (
        '<aside class="bs-label"><h3>Enerji ihtiyacın</h3><p class="serving"><span>Günlük tahmin</span><span>Mifflin-St Jeor</span></p>'
        f'<div class="range"><strong>{number(estimate.kcal_min, 0)}–{number(estimate.kcal_max, 0)}</strong><small>kcal</small></div>'
        f'<div class="bs-line"><b>Bazal metabolizma</b><span>{number(estimate.bmr_kcal, 0)} kcal</span></div>'
        + "".join(f'<p class="fine">{escape(n)}</p>' for n in estimate.notes)
        + "</aside>"
    )


def condition_panel(conditions: Sequence[Condition], sources: Mapping[int, Source]) -> str:
    if not conditions:
        return ""
    blocks = ""
    for c in conditions:
        used = [sources[i] for i in dict.fromkeys(r.source_id for r in c.rules) if i in sources]
        links = ", ".join(
            f'<a href="{escape(s.url or "", quote=True)}" target="_blank" rel="noopener">{escape(s.title)}</a>' for s in used
        )
        blocks += f'<div class="item"><b>{escape(c.name)}</b><p>{escape(c.summary)}</p><small>Kaynak: {links}</small></div>'
    return (
        f'<aside class="bs-label bs-conditions"><h3>Sağlık uyarıların</h3>{blocks}'
        '<p class="fine">Öğünlerin bu kurallarla karşılaştırılır. Uyarı çıkmaması gıdanın senin için kesin güvenli '
        "olduğunu göstermez; paketli ürünlerde etiketi de kontrol et.</p></aside>"
    )


def label_verdict(result: LabelAnalysis) -> str:
    extra = ""
    if result.verdict in (UNSUITABLE, CAUTION) and result.unknown:
        extra += f"<p>Ayrıca {len(result.unknown)} içerik hakkında bilgimiz yok.</p>"
    if result.unchecked_nutrients:
        extra += f"<p>Paketteki besin tablosundan şunlara da bak: {escape(join(list(result.unchecked_nutrients)))}.</p>"
    return (
        f'<div class="bs-verdict {result.verdict}"><h2>{escape(result.verdict_label)}</h2>'
        f"<p>{escape(VERDICT_TEXTS[result.verdict])}</p>{extra}</div>"
    )


def _label_item(finding: LabelFinding) -> str:
    reasons = ""
    for r in finding.reasons:
        cites = ", ".join(str(i) for i in r.source_ids)
        note = f" <small>(kaynak {escape(cites)})</small>" if cites else ""
        reasons += f"<p class=\"why\">{escape(capitalize(r.message))}{note}</p>"
    if finding.entry.kind == "explained":
        reasons += "<p><small>Yapay zekâ açıklaması, doğrulanmadı.</small></p>"
    return (
        f'<div class="item"><b>{escape(capitalize(finding.entry.name))}</b><p>{escape(finding.description)}</p>{reasons}'
        "</div>"
    )


def label_findings(result: LabelAnalysis) -> str:
    blocks = ""
    for status in (UNSUITABLE, CAUTION, UNKNOWN, EXPLAINED, UNSPECIFIED, OK):
        items = [f for f in result.findings if f.status == status]
        if items:
            blocks += (
                f'<section class="bs-found {status}"><h3>{escape(STATUS_LABELS[status])}<span>{len(items)} içerik</span></h3>'
                f'{"".join(_label_item(f) for f in items)}</section>'
            )
    return blocks


def percent_text(value: float | None) -> str:
    return "–" if value is None else f"%{number(value * 100, 1)}"


def score_board(summaries: Sequence[Summary]) -> str:
    metrics = (
        ("Gıda tanıma", "F1 puanı", lambda s: s.f1),
        ("Porsiyon doğruluğu", "gramı tolerans içinde bulunan kalemler", lambda s: s.portion_accuracy),
        ("Tam doğru öğün", "bütün gıda ve miktarları doğru cümleler", lambda s: s.case_accuracy),
        ("Enerji hatası", "ortalama sapma, düşük olan iyi", lambda s: s.energy_mape),
    )
    head = "".join(f"<th>{escape(s.method)}</th>" for s in summaries)
    rows = ""
    for name, note, pick in metrics:
        cells = "".join(f"<td>{percent_text(pick(s))}</td>" for s in summaries)
        rows += f"<tr><th>{name}<small>{note}</small></th>{cells}</tr>"
    return f'<table class="bs-score"><thead><tr><th></th>{head}</tr></thead><tbody>{rows}</tbody></table>'


def category_bars(summaries: Sequence[Summary]) -> str:
    categories = list(dict.fromkeys(c for s in summaries for c in s.by_category))
    rows = ""
    for category in categories:
        bars = ""
        for index, s in enumerate(summaries):
            value = s.by_category.get(category, (0, 0.0, 0.0))[2] * 100
            bars += f'<div>{meter(value, f"m{index}")}<em>{pct(value)}</em></div>'
        rows += f'<div class="cat"><b>{escape(capitalize(category))}</b><div>{bars}</div></div>'
    legend = "".join(f'<span class="m{i}">{escape(s.method)}</span>' for i, s in enumerate(summaries))
    legend = f'<div class="legend">{legend}</div>' if len(summaries) > 1 else ""
    return f'<div class="bs-cats">{legend}{rows}</div>'


def day_heading(day: str) -> str:
    return f'<div class="bs-day">{escape(day)}</div>'


def quote(text: str) -> str:
    return f'<p class="bs-quote">{escape(text)}</p>'


def _food_line(food: LoggedFood) -> str:
    grams = "" if food.amount_g is None else f"<span>{number(food.amount_g, 0)} g</span>"
    return f'<div class="bs-row plain"><b>{escape(capitalize(food.label))}</b>{grams}</div>'


def meal_log(slots: Mapping[str, Sequence[LoggedMeal]], note: str = "") -> str:
    count = sum(len(m) for m in slots.values())
    kcal = sum(m.kcal or 0 for meals in slots.values() for m in meals)
    body = ""
    for slot in MEAL_SLOTS:
        meals = slots.get(slot, ())
        total = sum(m.kcal or 0 for m in meals)
        figure = f"<em>{number(total, 0)} kcal</em>" if meals else "<em></em>"
        foods = "".join(_food_line(f) for m in meals for f in m.foods) or '<p class="empty">Henüz eklenmedi</p>'
        body += f'<section class="slot"><h4><span>{SLOT_LABELS[slot]}</span>{figure}</h4>{foods}</section>'
    extra = f'<p class="fine">{escape(note)}</p>' if note else ""
    meals_text = f"{count} öğün" if count else "Henüz öğün yok"
    return (
        f'<aside class="bs-label bs-log"><h3>Öğünlerim</h3><p class="serving"><span>Bugün</span><span>{meals_text}</span></p>'
        f'<div class="energy"><div><b>Toplam</b><small>bütün öğünler</small></div><strong>{number(kcal, 0)}</strong></div>'
        f"{body}{extra}</aside>"
    )


def week_summary(report: WeekReport) -> str:
    need = ""
    if report.kcal_range:
        low, high = report.kcal_range
        need = f"<small>ihtiyaç {number(low, 0)}–{number(high, 0)}</small>"
    cells = (
        ("Öğün", number(report.meal_count, 0), f"<small>{report.logged_days} gün kayıt</small>"),
        ("Haftalık enerji", f"{number(report.kcal_total, 0)}<i>kcal</i>", ""),
        ("Günlük ortalama", f"{number(report.kcal_average, 0)}<i>kcal</i>", need),
    )
    return '<div class="bs-week-stats">' + "".join(
        f"<div><span>{label}</span><strong>{value}</strong>{small}</div>" for label, value, small in cells
    ) + "</div>"


def week_table(report: WeekReport, today: str) -> str:
    head = "<th>Gün</th>" + "".join(f"<th>{SLOT_LABELS[s]}</th>" for s in MEAL_SLOTS) + '<th class="num">Enerji</th>'
    rows = ""
    for day in report.days:
        cells = ""
        for slot in MEAL_SLOTS:
            meals = day.slots[slot]
            foods = "".join(
                f"<li>{escape(capitalize(f.label))}{'' if f.amount_g is None else f' <small>{number(f.amount_g, 0)} g</small>'}</li>"
                for m in meals
                for f in m.foods
            )
            cells += f"<td><ul>{foods}</ul></td>" if foods else '<td class="none">–</td>'
        kcal = f"{number(day.kcal, 0)} kcal" if day.meal_count else "–"
        mark = ' class="today"' if day.day.isoformat() == today else ""
        rows += (
            f"<tr{mark}><th><b>{day.name}</b><small>{day.day.strftime('%d.%m')}</small></th>{cells}"
            f'<td class="num">{kcal}</td></tr>'
        )
    return f'<div class="bs-week-wrap"><table class="bs-week"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'


def week_nutrients(report: WeekReport) -> str:
    if not report.logged_days:
        return '<p class="fine">Bu hafta kayıtlı öğün yok.</p>'
    rows = ""
    for n in report.nutrients:
        tone = "full" if n.percent >= 100 else "warn" if n.percent < 50 else ""
        star = "*" if n.is_partial else ""
        rows += (
            f'<div class="bs-row week"><b>{escape(n.name)}</b><span>{amount(n.total, n.unit)}{star}</span>'
            f"<span>{amount(n.daily_average, n.unit)}</span>{meter(n.percent, tone)}<em>{pct(n.percent)}</em></div>"
        )
    head = '<div class="bs-row week head"><b></b><span>Haftalık toplam</span><span>Günlük ort.</span><span></span><em>Hedefe göre</em></div>'
    note = ""
    if any(n.is_partial for n in report.nutrients):
        note = '<p class="fine">* Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.</p>'
    return f'<div class="bs-week-nutrients">{head}{rows}</div>{note}'
