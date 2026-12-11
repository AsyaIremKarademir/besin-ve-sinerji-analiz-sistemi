from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from besin_sinerji.config import PROJECT_ROOT
from besin_sinerji.data import food_repository as repo
from besin_sinerji.text.matching import FoodIndex
from besin_sinerji.text.parser import MealParse, parse_meal
from besin_sinerji.text.portion import resolve_portion

EVAL_DIR = PROJECT_ROOT / "data" / "eval"
CASES_PATH = EVAL_DIR / "meals.json"
LLM_PREDICTIONS_PATH = EVAL_DIR / "llm_predictions.json"
PORTION_TOLERANCE = 0.10
ENERGY_CODE = "energy"
RULE_METHOD = "Kural tabanlı"
LLM_METHOD = "Gemini"


@dataclass(frozen=True)
class Item:
    food: str
    grams: float | None


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    category: str
    text: str
    expected: tuple[Mapping, ...]
    unknown: tuple[str, ...] = ()


@dataclass(frozen=True)
class CaseScore:
    case: EvalCase
    gold: tuple[Item, ...]
    predicted: tuple[Item, ...]
    true_positives: int
    portion_errors: tuple[float, ...]
    portion_hits: int
    portion_total: int
    gold_energy: float
    predicted_energy: float

    @property
    def false_positives(self) -> int:
        return len(self.predicted) - self.true_positives

    @property
    def false_negatives(self) -> int:
        return len(self.gold) - self.true_positives

    @property
    def correct(self) -> bool:
        return self.false_positives == 0 and self.false_negatives == 0 and self.portion_hits == self.portion_total


@dataclass(frozen=True)
class Summary:
    method: str
    cases: int
    precision: float
    recall: float
    f1: float
    portion_accuracy: float
    portion_mae: float | None
    energy_mape: float | None
    case_accuracy: float
    by_category: dict[str, tuple[int, float, float]] = field(default_factory=dict)
    failures: tuple[CaseScore, ...] = ()


def load_cases(path: Path = CASES_PATH) -> list[EvalCase]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        EvalCase(
            case_id=row["id"],
            category=row["kategori"],
            text=row["metin"],
            expected=tuple(row.get("beklenen") or ()),
            unknown=tuple(row.get("bilinmeyen") or ()),
        )
        for row in data
    ]


def food_ids_by_name(index: FoodIndex) -> dict[str, int]:
    return {name: food_id for food_id, name in index.names.items()}


def gold_items(index: FoodIndex, case: EvalCase) -> tuple[Item, ...]:
    ids = food_ids_by_name(index)
    items: list[Item] = []
    for row in case.expected:
        name = row["gida"]
        if name not in ids:
            raise ValueError(f"{case.case_id}: '{name}' veri tabanında yok")
        unit = row.get("olcu")
        portion = resolve_portion(float(row["miktar"]), unit, index.portions.get(ids[name], {}))
        if portion.amount_g is None:
            raise ValueError(f"{case.case_id}: '{name}' için '{unit}' grama çevrilemiyor")
        items.append(Item(name, portion.amount_g))
    return tuple(items)


def items_from_parse(parse: MealParse) -> tuple[Item, ...]:
    return tuple(Item(i.food_name, i.amount_g) for i in parse.items if i.food_id is not None)


def rule_items(index: FoodIndex, case: EvalCase) -> tuple[Item, ...]:
    return items_from_parse(parse_meal(index, case.text))


def energy_table(conn: sqlite3.Connection, index: FoodIndex) -> dict[str, float]:
    values = repo.get_nutrients_for_foods(conn, index.names)
    table: dict[str, float] = {}
    for food_id, nutrients in values.items():
        energy = nutrients.get(ENERGY_CODE)
        if energy is not None and energy.amount_per_100g is not None:
            table[index.names[food_id]] = energy.amount_per_100g
    return table


def total_energy(items: Iterable[Item], energy: Mapping[str, float]) -> float:
    return sum(i.grams * energy.get(i.food, 0.0) / 100 for i in items if i.grams is not None)


def portion_correct(gold: float, predicted: float | None, tolerance: float = PORTION_TOLERANCE) -> bool:
    return predicted is not None and abs(predicted - gold) <= max(tolerance * gold, 1.0)


def score_case(
    case: EvalCase, gold: Sequence[Item], predicted: Sequence[Item], energy: Mapping[str, float]
) -> CaseScore:
    remaining = [p for p in predicted]
    errors: list[float] = []
    hits = 0
    matched = 0
    for g in gold:
        partner = next((p for p in remaining if p.food == g.food), None)
        if partner is None:
            continue
        remaining.remove(partner)
        matched += 1
        if partner.grams is not None:
            errors.append(abs(partner.grams - g.grams))
        if portion_correct(g.grams, partner.grams):
            hits += 1
    return CaseScore(
        case=case,
        gold=tuple(gold),
        predicted=tuple(predicted),
        true_positives=matched,
        portion_errors=tuple(errors),
        portion_hits=hits,
        portion_total=len(gold),
        gold_energy=total_energy(gold, energy),
        predicted_energy=total_energy(predicted, energy),
    )


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def _f1(precision: float, recall: float) -> float:
    return _ratio(2 * precision * recall, precision + recall)


def _prf(scores: Sequence[CaseScore]) -> tuple[float, float, float]:
    tp = sum(s.true_positives for s in scores)
    precision = _ratio(tp, tp + sum(s.false_positives for s in scores))
    recall = _ratio(tp, tp + sum(s.false_negatives for s in scores))
    return precision, recall, _f1(precision, recall)


def summarize(method: str, scores: Sequence[CaseScore]) -> Summary:
    precision, recall, f1 = _prf(scores)
    errors = [e for s in scores for e in s.portion_errors]
    energy_errors = [abs(s.predicted_energy - s.gold_energy) / s.gold_energy for s in scores if s.gold_energy > 0]
    categories: dict[str, list[CaseScore]] = {}
    for s in scores:
        categories.setdefault(s.case.category, []).append(s)
    by_category = {
        name: (len(group), _prf(group)[2], _ratio(sum(s.correct for s in group), len(group)))
        for name, group in categories.items()
    }
    return Summary(
        method=method,
        cases=len(scores),
        precision=precision,
        recall=recall,
        f1=f1,
        portion_accuracy=_ratio(sum(s.portion_hits for s in scores), sum(s.portion_total for s in scores)),
        portion_mae=sum(errors) / len(errors) if errors else None,
        energy_mape=sum(energy_errors) / len(energy_errors) if energy_errors else None,
        case_accuracy=_ratio(sum(s.correct for s in scores), len(scores)),
        by_category=by_category,
        failures=tuple(s for s in scores if not s.correct),
    )


def evaluate(
    method: str,
    cases: Sequence[EvalCase],
    index: FoodIndex,
    energy: Mapping[str, float],
    predictions: Mapping[str, Sequence[Item]],
) -> Summary:
    scores = [
        score_case(case, gold_items(index, case), predictions[case.case_id], energy)
        for case in cases
        if case.case_id in predictions
    ]
    return summarize(method, scores)


def rule_predictions(index: FoodIndex, cases: Iterable[EvalCase]) -> dict[str, tuple[Item, ...]]:
    return {case.case_id: rule_items(index, case) for case in cases}


def load_llm_predictions(path: Path = LLM_PREDICTIONS_PATH) -> dict:
    if not Path(path).exists():
        return {"model": None, "tahminler": {}}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_llm_predictions(data: Mapping, path: Path = LLM_PREDICTIONS_PATH) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def llm_items(data: Mapping, cases: Iterable[EvalCase]) -> dict[str, tuple[Item, ...]]:
    stored = data.get("tahminler", {})
    result: dict[str, tuple[Item, ...]] = {}
    for case in cases:
        entry = stored.get(case.case_id)
        if not entry or entry.get("hata") or entry.get("metin") != case.text:
            continue
        result[case.case_id] = tuple(Item(k["gida"], k.get("gram")) for k in entry.get("kalemler", []))
    return result


def run_evaluation(
    conn: sqlite3.Connection,
    cases: Sequence[EvalCase],
    rule: bool = True,
    llm_data: Mapping | None = None,
) -> tuple[list[Summary], dict[str, str]]:
    index = FoodIndex.from_connection(conn)
    energy = energy_table(conn, index)
    summaries: list[Summary] = []
    meta = {"Vaka sayısı": str(len(cases)), "Porsiyon toleransı": f"±%{PORTION_TOLERANCE * 100:.0f}"}
    if rule:
        summaries.append(evaluate(RULE_METHOD, cases, index, energy, rule_predictions(index, cases)))
    predictions = llm_items(llm_data, cases) if llm_data else {}
    if predictions:
        summaries.append(evaluate(LLM_METHOD, cases, index, energy, predictions))
        meta["Gemini modeli"] = str(llm_data.get("model"))
        meta["Gemini tahmin tarihi"] = str(llm_data.get("tarih", "–"))
        if len(predictions) < len(cases):
            meta["Gemini kapsamı"] = f"{len(predictions)}/{len(cases)} vaka (eksikler hesaba katılmadı)"
    return summaries, meta


def _pct(value: float | None) -> str:
    return "–" if value is None else f"%{value * 100:.1f}".replace(".", ",")


def _num(value: float | None, unit: str = "") -> str:
    return "–" if value is None else f"{value:.1f}{unit}".replace(".", ",")


def items_text(items: Iterable[Item]) -> str:
    parts = [f"{i.food} ({_num(i.grams, ' g')})" for i in items]
    return ", ".join(parts) or "—"


def render_markdown(summaries: Sequence[Summary], meta: Mapping[str, str] | None = None) -> str:
    lines = ["# Öğün Ayrıştırma Değerlendirmesi", ""]
    for key, value in (meta or {}).items():
        lines.append(f"- **{key}:** {value}")
    if meta:
        lines.append("")
    lines += [
        "## Genel sonuçlar",
        "",
        "| Yöntem | Vaka | Kesinlik | Duyarlılık | F1 | Porsiyon doğruluğu (±%10) | Porsiyon MAE | Enerji MAPE | Tam doğru vaka |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in summaries:
        lines.append(
            f"| {s.method} | {s.cases} | {_pct(s.precision)} | {_pct(s.recall)} | {_pct(s.f1)} | "
            f"{_pct(s.portion_accuracy)} | {_num(s.portion_mae, ' g')} | {_pct(s.energy_mape)} | {_pct(s.case_accuracy)} |"
        )
    categories = list(dict.fromkeys(c for s in summaries for c in s.by_category))
    lines += ["", "## Kategori bazında", ""]
    lines.append("| Kategori | Vaka | " + " | ".join(f"{s.method} F1 | {s.method} tam doğru" for s in summaries) + " |")
    lines.append("|---|---|" + "---|---|" * len(summaries))
    for category in categories:
        count = next(s.by_category[category][0] for s in summaries if category in s.by_category)
        cells = []
        for s in summaries:
            _, f1, accuracy = s.by_category.get(category, (0, None, None))
            cells.append(f"{_pct(f1)} | {_pct(accuracy)}")
        lines.append(f"| {category} | {count} | " + " | ".join(cells) + " |")
    for s in summaries:
        lines += ["", f"## Hatalı vakalar: {s.method} ({len(s.failures)})", ""]
        if not s.failures:
            lines.append("Hatalı vaka yok.")
            continue
        lines += ["| Vaka | Metin | Beklenen | Tahmin |", "|---|---|---|---|"]
        for f in s.failures:
            lines.append(f"| {f.case.case_id} | {f.case.text} | {items_text(f.gold)} | {items_text(f.predicted)} |")
    return "\n".join(lines) + "\n"
