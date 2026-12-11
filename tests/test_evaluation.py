from __future__ import annotations

import pytest

from besin_sinerji import evaluation as ev
from besin_sinerji import service
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.text.matching import FoodIndex


@pytest.fixture(scope="module")
def seeded():
    connection = connect(MEMORY_DB)
    service.prepare_database(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def index(seeded):
    return FoodIndex.from_connection(seeded)


@pytest.fixture(scope="module")
def energy(seeded, index):
    return ev.energy_table(seeded, index)


@pytest.fixture(scope="module")
def cases():
    return ev.load_cases()


def case(expected=(), category="test", case_id="t-1", text="metin"):
    return ev.EvalCase(case_id, category, text, tuple(expected))


def test_case_ids_are_unique(cases):
    ids = [c.case_id for c in cases]
    assert len(ids) == len(set(ids))


def test_set_covers_every_category_with_several_cases(cases):
    counts = {}
    for c in cases:
        counts[c.category] = counts.get(c.category, 0) + 1
    assert len(counts) >= 8
    assert all(n >= 5 for n in counts.values())


def test_every_gold_item_resolves_to_grams(index, cases):
    for c in cases:
        for item in ev.gold_items(index, c):
            assert item.grams is not None and item.grams > 0


def test_unknown_foods_are_really_missing_from_database(index, cases):
    names = set(index.names.values())
    for c in cases:
        for word in c.unknown:
            assert word not in names
            assert ev.rule_items(index, ev.EvalCase(c.case_id, c.category, f"1 porsiyon {word}", ())) == ()


def test_gold_items_reject_unknown_food(index):
    with pytest.raises(ValueError, match="veri tabanında yok"):
        ev.gold_items(index, case([{"gida": "uydurma gıda", "miktar": 1, "olcu": "adet"}]))


def test_gold_items_reject_unconvertible_unit(index):
    with pytest.raises(ValueError, match="grama çevrilemiyor"):
        ev.gold_items(index, case([{"gida": "yumurta", "miktar": 1, "olcu": "kova"}]))


def test_gold_items_use_database_portions(index):
    items = ev.gold_items(index, case([{"gida": "yumurta", "miktar": 2, "olcu": "adet"}, {"gida": "süt", "miktar": 250, "olcu": "ml"}]))
    assert items == (ev.Item("yumurta", 100.0), ev.Item("süt", 250.0))


def test_portion_tolerance():
    assert ev.portion_correct(100.0, 109.0)
    assert not ev.portion_correct(100.0, 111.0)
    assert ev.portion_correct(5.0, 5.9)
    assert not ev.portion_correct(100.0, None)


def test_score_case_counts_matches_and_portions():
    gold = [ev.Item("yumurta", 100.0), ev.Item("çay", 100.0)]
    predicted = [ev.Item("yumurta", 100.0), ev.Item("çay", 200.0), ev.Item("simit", 110.0)]
    score = ev.score_case(case(), gold, predicted, {"yumurta": 143.0, "çay": 1.0, "simit": 275.0})
    assert (score.true_positives, score.false_positives, score.false_negatives) == (2, 1, 0)
    assert score.portion_hits == 1 and score.portion_total == 2
    assert score.portion_errors == (0.0, 100.0)
    assert score.gold_energy == pytest.approx(144.0)
    assert score.predicted_energy == pytest.approx(143.0 + 2.0 + 302.5)
    assert not score.correct


def test_score_case_pairs_duplicate_foods_once():
    gold = [ev.Item("muz", 120.0)]
    predicted = [ev.Item("muz", 120.0), ev.Item("muz", 120.0)]
    score = ev.score_case(case(), gold, predicted, {})
    assert (score.true_positives, score.false_positives) == (1, 1)


def test_empty_gold_and_prediction_is_correct():
    score = ev.score_case(case(), [], [], {})
    assert score.correct
    assert score.gold_energy == 0


def test_summarize_metrics():
    perfect = ev.score_case(case(category="a", case_id="1"), [ev.Item("muz", 120.0)], [ev.Item("muz", 120.0)], {"muz": 89.0})
    missed = ev.score_case(case(category="b", case_id="2"), [ev.Item("elma", 180.0)], [ev.Item("armut", 180.0)], {"elma": 52.0, "armut": 57.0})
    summary = ev.summarize("deneme", [perfect, missed])
    assert summary.precision == pytest.approx(0.5)
    assert summary.recall == pytest.approx(0.5)
    assert summary.f1 == pytest.approx(0.5)
    assert summary.case_accuracy == pytest.approx(0.5)
    assert summary.portion_accuracy == pytest.approx(0.5)
    assert summary.portion_mae == pytest.approx(0.0)
    assert summary.energy_mape == pytest.approx((0 + abs(57 - 52) / 52) / 2)
    assert summary.by_category == {"a": (1, 1.0, 1.0), "b": (1, 0.0, 0.0)}
    assert [f.case.case_id for f in summary.failures] == ["2"]


def test_summarize_without_cases():
    summary = ev.summarize("boş", [])
    assert summary.f1 == 0.0
    assert summary.portion_mae is None
    assert summary.energy_mape is None


def test_rule_based_evaluation_runs_on_full_set(index, energy, cases):
    summary = ev.evaluate("Kural tabanlı", cases, index, energy, ev.rule_predictions(index, cases))
    assert summary.cases == len(cases)
    for value in (summary.precision, summary.recall, summary.f1, summary.portion_accuracy, summary.case_accuracy):
        assert 0.0 <= value <= 1.0
    assert summary.f1 > 0.8


def test_run_evaluation_adds_llm_only_when_predictions_exist(seeded):
    cases = [case([{"gida": "muz", "miktar": 1, "olcu": "adet"}], case_id="a", text="1 muz")]
    summaries, meta = ev.run_evaluation(seeded, cases, llm_data={"tahminler": {}})
    assert [s.method for s in summaries] == [ev.RULE_METHOD]
    data = {"model": "m", "tarih": "2026-12-11", "tahminler": {"a": {"metin": "1 muz", "kalemler": [{"gida": "muz", "gram": 120.0}]}}}
    summaries, meta = ev.run_evaluation(seeded, cases, rule=False, llm_data=data)
    assert [s.method for s in summaries] == [ev.LLM_METHOD]
    assert summaries[0].case_accuracy == 1.0
    assert meta["Gemini modeli"] == "m"


def test_llm_items_skip_errors_and_changed_texts():
    cases = [case(case_id="a", text="1 muz"), case(case_id="b", text="1 elma"), case(case_id="c", text="1 armut")]
    data = {
        "tahminler": {
            "a": {"metin": "1 muz", "kalemler": [{"gida": "muz", "gram": 120.0}], "hata": None},
            "b": {"metin": "1 elma", "kalemler": [], "hata": "APIError: 429"},
            "c": {"metin": "2 armut", "kalemler": [{"gida": "armut", "gram": 360.0}], "hata": None},
        }
    }
    assert ev.llm_items(data, cases) == {"a": (ev.Item("muz", 120.0),)}


def test_llm_predictions_round_trip(tmp_path):
    path = tmp_path / "tahmin.json"
    assert ev.load_llm_predictions(path) == {"model": None, "tahminler": {}}
    data = {"model": "m", "tahminler": {"a": {"metin": "çay", "kalemler": [], "hata": None}}}
    ev.save_llm_predictions(data, path)
    assert ev.load_llm_predictions(path) == data


def test_render_markdown_lists_methods_and_failures():
    good = ev.score_case(case(category="basit", case_id="1"), [ev.Item("muz", 120.0)], [ev.Item("muz", 120.0)], {})
    bad = ev.score_case(case(category="basit", case_id="2", text="1 elma"), [ev.Item("elma", 180.0)], [], {})
    report = ev.render_markdown([ev.summarize("A", [good]), ev.summarize("B", [good, bad])], {"Vaka sayısı": "2"})
    assert "| A | 1 |" in report
    assert "| B | 2 |" in report
    assert "| basit | 1 |" in report
    assert "Hatalı vaka yok." in report
    assert "| 2 | 1 elma | elma (180,0 g) | — |" in report
