from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date

from besin_sinerji import service
from besin_sinerji.analysis import MealAnalysis
from besin_sinerji.assistant.agent import AssistantReply
from besin_sinerji.data.models import Condition, MealItem, Source
from besin_sinerji.nutrition.advice import DailyAdvice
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
)
from besin_sinerji.response.advice import half_portion
from besin_sinerji.response.view import (
    LINK_LABELS,
    day_note_lines,
    day_nutrients,
    details_text,
    fallback_text,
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
from besin_sinerji.weekly import MEAL_SLOTS, SLOT_LABELS, LoggedMeal, WeekReport, by_slot, week_label

CONDITION_NOTE = (
    "Öğünlerin bu kurallarla karşılaştırılır. Uyarı çıkmaması gıdanın senin için kesin güvenli olduğunu göstermez; "
    "paketli ürünlerde etiketi de kontrol et."
)


@dataclass
class ChatSession:
    day: str
    history: list = field(default_factory=list)
    items: list[MealItem] = field(default_factory=list)
    meals: int = 0
    logged: list[LoggedMeal] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)


class ChatStore:
    def __init__(self) -> None:
        self._sessions: dict[int, ChatSession] = {}
        self._lock = threading.Lock()

    def get(self, profile_id: int) -> ChatSession:
        with self._lock:
            session = self._sessions.get(profile_id)
            if session is None or session.day != service.today():
                today = service.today()
                self._sessions = {k: s for k, s in self._sessions.items() if s.day == today}
                session = self._sessions[profile_id] = ChatSession(today)
            return session

    def clear_chat(self, profile_id: int) -> None:
        session = self.get(profile_id)
        session.history.clear()
        session.items.clear()
        session.meals = 0
        session.logged.clear()

    def forget(self, profile_id: int) -> None:
        with self._lock:
            self._sessions.pop(profile_id, None)


def _macros(macros: Sequence[MacroShare]) -> list[dict]:
    return [
        {
            "code": m.code,
            "name": MACRO_LABELS[m.code],
            "percent": m.percent_of_energy,
            "position": POSITION_LABELS.get(m.position) if m.position else None,
        }
        for m in macros
    ]


def _energy(energy: EnergyComparison | None) -> dict:
    if energy is None:
        return {"kcal": None, "percent_of_need": None}
    return {"kcal": energy.kcal, "percent_of_need": energy.percent_of_mid}


def _pair(match: RuleMatch, analysis: MealAnalysis) -> dict:
    rule = match.rule
    first, second = pair_sides(match, analysis.meal)
    return {
        "direction": rule.direction,
        "link": LINK_LABELS.get(rule.direction, ""),
        "first": {"main": first[0], "note": first[1]},
        "second": {"main": second[0], "note": second[1]},
        "text": " ".join(t for t in (rule.effect_text, rule.suggestion_text) if t),
        "evidence": capitalize(EVIDENCE_LABELS.get(rule.evidence_level, rule.evidence_level)),
        "source_ids": sorted(rule.source_ids),
    }


def _top(nutrients: Iterable[NutrientComparison]) -> tuple[list[dict], bool]:
    top = top_nutrients(nutrients)
    return [nutrient_view(c) for c in top], has_partial(top)


def meal_card(analysis: MealAnalysis) -> dict:
    meal, comparison, rules = analysis.meal, analysis.comparison, analysis.rules
    statuses = {i.display_name: i.portion_status for i in analysis.parse.items if i.food_id is not None}
    kcal = comparison.energy.kcal if comparison.energy else None
    foods = []
    for item in meal.items:
        value = item.values.get("energy")
        foods.append(
            {
                "name": capitalize(item.label),
                "grams": item.amount_g,
                "estimated": statuses.get(item.label) == "estimated",
                "kcal": value,
                "share": value / kcal * 100 if value is not None and kcal else None,
            }
        )
    alerts, hints = split_warnings(map(asdict, analysis.checks.warnings), rule_texts(rules.by_direction("caution")))
    top, partial = _top(comparison.nutrients.values())
    return {
        "meal_time": MEAL_TIME_LABELS.get(analysis.parse.meal_time, "Öğün"),
        "food_count": len(meal.items),
        "total_g": meal.total_g,
        **_energy(comparison.energy),
        "foods": foods,
        "alerts": [capitalize(a) for a in alerts],
        "hints": [capitalize(h) for h in hints],
        "macros": _macros(comparison.macros),
        "top": top,
        "partial": partial,
        "pairs": [_pair(m, analysis) for d in LINK_LABELS for m in rules.by_direction(d)],
        "context": [*rule_texts(rules.by_direction("context")), *(w.message for w in analysis.checks.favors)],
    }


def saved_card(summary: Mapping, meal_time: str) -> dict | None:
    items = summary["items"]
    if not items:
        return None
    alerts, hints = split_warnings(summary.get("warnings", []))
    top, partial = _top(NutrientComparison(**c) for c in summary["nutrients"].values())
    energy = EnergyComparison(**summary["energy"]) if summary.get("energy") else None
    return {
        "meal_time": MEAL_TIME_LABELS.get(meal_time, "Öğün"),
        "food_count": len(items),
        "total_g": summary["total_g"],
        **_energy(energy),
        "foods": [
            {"name": capitalize(i["label"]), "grams": i["amount_g"], "estimated": False, "kcal": None, "share": None}
            for i in items
        ],
        "alerts": [capitalize(a) for a in alerts],
        "hints": [capitalize(h) for h in hints],
        "macros": _macros([MacroShare(**m) for m in summary.get("macros", [])]),
        "top": top,
        "partial": partial,
        "pairs": [],
        "context": [],
    }


def _breakdown(analysis: MealAnalysis) -> list[dict]:
    items = analysis.meal.items
    rows = []
    for c in analysis.comparison.nutrients.values():
        if c.amount is None:
            continue
        rows.append(
            {
                "name": c.name,
                "unit": c.unit,
                "total": c.amount,
                "percent": c.percent_of_target,
                "foods": [
                    {"name": f"{capitalize(i.label)} ({number(i.amount_g, 0)} g)", "value": i.values.get(c.code)}
                    for i in items
                ],
            }
        )
    rows.sort(key=lambda r: (r["percent"] is None, -(r["percent"] or 0)))
    return rows


def _nutrients(analysis: MealAnalysis) -> list[dict]:
    return [
        {
            "name": r["Besin ögesi"],
            "amount": r["Miktar"],
            "unit": r["Birim"],
            "target": r["Günlük hedef"],
            "percent": r["Hedefe göre %"],
            "data": r["Veri"],
        }
        for r in service.nutrient_rows(analysis)
    ]


def reply_message(reply: AssistantReply) -> dict:
    latest = reply.latest
    if latest is None or not latest.analysis.meal.items:
        return {"text": reply.text, "card": None, "saved": False}
    analysis = latest.analysis
    return {
        "text": fallback_text(reply.text, analysis) if reply.fallback else reply.text,
        "card": meal_card(analysis),
        "breakdown": _breakdown(analysis),
        "nutrients": _nutrients(analysis),
        "details": details_text(analysis),
        "saved": any(a.saved for a in reply.analyses),
    }


def day_payload(advice: DailyAdvice) -> dict:
    energy = advice.comparison.energy
    shown = day_nutrients(advice)
    if advice.meal_count:
        rows = [nutrient_view(c) for c in shown]
    else:
        rows = [{"name": c.name, "value": "", "percent": 0, "percent_text": "%0", "tone": "", "missing": False} for c in shown]
    gauge = None
    if advice.meal_count and energy is not None and energy.kcal is not None:
        gauge = {"kcal": energy.kcal, "state": gauge_state(energy, advice.energy_left)}
    gaps = []
    for gap in advice.gaps:
        if gap.code not in advice.suggestions:
            continue
        gaps.append(
            {
                "name": gap.name,
                "text": f"{amount(gap.amount, gap.unit)} aldın, {amount(gap.remaining, gap.unit)} eksik."
                + (" Bazı gıdalarda veri eksik." if gap.is_partial else ""),
                "percent": gap.percent_of_target,
                "foods": [
                    {
                        "name": capitalize(s.name),
                        "portion": f"{s.portion.label}, {number(s.portion.grams, 0)} g"
                        + ("" if s.kcal is None else f", {number(s.kcal, 0)} kcal"),
                        "percent": s.percent_of_target,
                        "gain": f"{amount(s.amount, s.unit)}{' (tahmini)' if s.estimated else ''}, {suggestion_cover(s)}",
                        "half": half_portion(s),
                        "also": f"Ayrıca {join(list(s.also_covers))}" if s.also_covers else None,
                    }
                    for s in advice.suggestions[gap.code]
                ],
            }
        )
    return {
        "meal_count": advice.meal_count,
        "kcal": energy.kcal if energy and advice.meal_count else 0,
        "need": None if energy is None else {"min": energy.kcal_min, "max": energy.kcal_max},
        "gauge": gauge,
        "macros": _macros(advice.comparison.macros) if gauge else [],
        "nutrients": rows,
        "partial": bool(advice.meal_count) and has_partial(shown),
        "gaps": gaps,
        "all_met": not advice.suggestions,
        "notes": day_note_lines(advice),
    }


def _slots(slots: Mapping[str, Sequence[LoggedMeal]]) -> list[dict]:
    return [
        {
            "code": code,
            "name": SLOT_LABELS[code],
            "meal_count": len(slots[code]),
            "kcal": sum(m.kcal or 0 for m in slots[code]),
            "foods": [{"name": capitalize(f.label), "grams": f.amount_g} for m in slots[code] for f in m.foods],
        }
        for code in MEAL_SLOTS
    ]


def log_payload(meals: Sequence[LoggedMeal]) -> dict:
    return {
        "meal_count": len(meals),
        "kcal": sum(m.kcal or 0 for m in meals),
        "slots": _slots(by_slot(meals)),
        "has_unsaved": any(not m.saved for m in meals),
    }


def _nutrient_tone(percent: float) -> str:
    return "full" if percent >= 100 else "warn" if percent < 50 else ""


def week_payload(report: WeekReport, options: Sequence[date], today: date) -> dict:
    return {
        "start": report.start.isoformat(),
        "is_current": report.start <= today <= report.end,
        "weeks": [{"start": d.isoformat(), "label": week_label(d, today)} for d in options],
        "meal_count": report.meal_count,
        "logged_days": report.logged_days,
        "kcal_total": report.kcal_total,
        "kcal_average": report.kcal_average,
        "need": None if report.kcal_range is None else {"min": report.kcal_range[0], "max": report.kcal_range[1]},
        "days": [
            {
                "name": d.name,
                "date": d.day.strftime("%d.%m"),
                "is_today": d.day == today,
                "meal_count": d.meal_count,
                "kcal": d.kcal,
                "slots": [s for s in _slots(d.slots) if s["foods"]],
            }
            for d in report.days
        ],
        "nutrients": [
            {
                "name": n.name,
                "total": amount(n.total, n.unit) + ("*" if n.is_partial else ""),
                "average": amount(n.daily_average, n.unit),
                "percent": n.percent,
                "tone": _nutrient_tone(n.percent),
            }
            for n in report.nutrients
        ],
        "partial": any(n.is_partial for n in report.nutrients),
    }


def energy_payload(estimate: EnergyEstimate) -> dict:
    return {
        "kcal_min": estimate.kcal_min,
        "kcal_max": estimate.kcal_max,
        "bmr": estimate.bmr_kcal,
        "notes": list(estimate.notes),
    }


def conditions_payload(conditions: Sequence[Condition], sources: Mapping[int, Source]) -> dict:
    items = []
    for c in conditions:
        used = [sources[i] for i in dict.fromkeys(r.source_id for r in c.rules) if i in sources]
        items.append(
            {"name": c.name, "summary": c.summary, "sources": [{"title": s.title, "url": s.url} for s in used]}
        )
    return {"items": items, "note": CONDITION_NOTE if items else None}


def history_payload(entries: Sequence[service.HistoryEntry]) -> list[dict]:
    result = []
    for entry in entries:
        meal = entry.meal
        day, clock = service.local_time(meal.created_at).split(" ")
        record = entry.analysis
        result.append(
            {
                "id": meal.meal_id,
                "day": day,
                "time": clock,
                "meal_time": MEAL_TIME_LABELS.get(meal.meal_time, "Öğün"),
                "text": meal.raw_text,
                "card": saved_card(record.nutrient_summary, meal.meal_time) if record else None,
                "details": record.response_text if record else None,
            }
        )
    return result
