from __future__ import annotations

import json

import pytest
from google.genai import errors, types

from besin_sinerji import service
from besin_sinerji.assistant.label_explainer import (
    MAX_ATTEMPTS,
    MAX_TERMS,
    ExplainerError,
    LabelExplainer,
    LimitReachedError,
    prepare_terms,
)
from besin_sinerji.config import load_settings
from besin_sinerji.data import condition_repository, label_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, LabelExplanation, UserProfile
from besin_sinerji.data.seed import seed_all
from besin_sinerji.rules.label import analyze_label


@pytest.fixture(scope="module")
def seeded():
    connection = connect(MEMORY_DB)
    service.prepare_database(connection)
    yield connection
    connection.close()


@pytest.fixture
def conn(seeded):
    seeded.execute("SAVEPOINT test")
    yield seeded
    seeded.execute("ROLLBACK TO test")
    seeded.execute("RELEASE test")


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append((model, contents))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class FakeClient:
    def __init__(self, *responses):
        self.models = FakeModels(responses)


def _response(*rows):
    text = rows[0] if rows and isinstance(rows[0], str) else json.dumps(list(rows), ensure_ascii=False)
    content = types.Content(role="model", parts=[types.Part(text=text)])
    return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


def _row(number, description="Bir içerik.", tags=(), known=True):
    return {"no": number, "tanindi": known, "aciklama": description, "ozellikler": list(tags)}


def _api_error(code):
    return errors.APIError(code, {"error": {"message": "x", "status": "X"}})


def _explainer(conn, client):
    return LabelExplainer(client, ("a", "b"), condition_repository.label_tag_names(conn))


def _profile(*conditions, **changes):
    fields = {"age": 35, "sex": "female", "height_cm": 165.0, "weight_kg": 65.0, "activity_level": "active"}
    return UserProfile(**{**fields, "conditions": conditions, **changes})


def test_all_terms_go_in_one_request(conn):
    client = FakeClient(_response(_row(2, "İkinci."), _row(1, "Birinci.", ["gluten"])))
    found = _explainer(conn, client).explain(["zorbalin", "kestirol"], lambda: True)

    assert client.models.calls == [("a", "1. zorbalin\n2. kestirol")]
    assert {e.term: (e.description, e.tags) for e in found} == {
        "kestirol": ("İkinci.", ()),
        "zorbalin": ("Birinci.", ("gluten",)),
    }


@pytest.mark.parametrize("error", [_api_error(503), _api_error(429), TimeoutError()])
def test_temporary_error_tries_once_more(conn, error):
    used = []
    client = FakeClient(error, _response(_row(1)))
    found = _explainer(conn, client).explain(["zorbalin"], lambda: used.append(1) or True)

    assert [model for model, _ in client.models.calls] == ["a", "b"]
    assert len(used) == 2
    assert found[0].model == "b"


def test_errors_never_use_more_than_the_allowed_attempts(conn):
    client = FakeClient(*[_api_error(503)] * 10)
    with pytest.raises(ExplainerError):
        _explainer(conn, client).explain(["zorbalin"], lambda: True)
    assert len(client.models.calls) == MAX_ATTEMPTS

    client = FakeClient(_api_error(400), _response(_row(1)))
    with pytest.raises(ExplainerError):
        _explainer(conn, client).explain(["zorbalin"], lambda: True)
    assert len(client.models.calls) == 1


def test_daily_limit_blocks_requests(conn):
    reserve = lambda: label_repository.reserve_request(conn, "2026-12-17", 2)  # noqa: E731
    client = FakeClient(_response(_row(1)), _response(_row(1)), _response(_row(1)))
    explainer = _explainer(conn, client)
    explainer.explain(["bir şey"], reserve)
    explainer.explain(["bir şey"], reserve)
    with pytest.raises(LimitReachedError):
        explainer.explain(["bir şey"], reserve)

    assert len(client.models.calls) == 2
    assert label_repository.requests_on(conn, "2026-12-17") == 2
    assert label_repository.requests_on(conn, "2026-12-18") == 0
    assert label_repository.reserve_request(conn, "2026-12-18", 2)


def test_nothing_to_ask_means_no_request(conn):
    client = FakeClient()

    assert _explainer(conn, client).explain(["", " a "], lambda: True) == []
    assert client.models.calls == []


def test_terms_are_limited():
    assert prepare_terms(["aaa", "aaa", " b  cc ", "x" * 200]) == ["aaa", "b cc"]
    assert len(prepare_terms([f"madde {i}" for i in range(50)])) == MAX_TERMS


@pytest.mark.parametrize("text", ["bozuk", "{}", '"x"'])
def test_broken_answer_is_an_error(conn, text):
    with pytest.raises(ExplainerError):
        _explainer(conn, FakeClient(_response(text))).explain(["zorbalin"], lambda: True)


def test_unexpected_rows_and_tags_are_dropped(conn):
    rows = (_row(9), _row(1, "Tatlandırır.", ["gluten", "uydurma"]), "x" and {"no": "iki"})
    found = _explainer(conn, FakeClient(_response(*rows))).explain(["zorbalin"], lambda: True)

    assert [(e.term, e.tags) for e in found] == [("zorbalin", ("gluten",))]


def test_assurances_are_removed_from_the_text(conn):
    rows = (_row(1, "Kıvam verir. Çölyak hastaları için güvenlidir. Gluten içermez."), _row(2, "Tamamen zararsızdır."))
    found = _explainer(conn, FakeClient(_response(*rows))).explain(["zorbalin", "kestirol"], lambda: True)

    assert found[0].description == "Kıvam verir."
    assert not found[1].recognized


def test_no_key_means_no_explainer(conn, clean_env):
    assert LabelExplainer.from_settings(load_settings(clean_env), {}) is None


def _save(conn, *explanations):
    label_repository.save_explanations(conn, explanations)


def test_saved_explanation_is_used_and_not_asked_again(conn):
    text = "pirinç, Zorbalin"
    assert analyze_label(conn, text, _profile()).unasked == ("Zorbalin",)
    _save(conn, LabelExplanation("zorbalin", True, "Kıvam verir.", (), "a"))
    result = analyze_label(conn, text, _profile("celiac"))

    assert result.unasked == ()
    assert result.verdict == "explained"
    assert not result.is_complete
    assert [f.description for f in result.explained] == ["Kıvam verir."]


def test_explanation_can_warn_but_never_decides(conn):
    _save(conn, LabelExplanation("zorbalin", True, "Tahıldan elde edilir.", ("gluten", "milk"), "a"))
    profile = _profile("celiac", allergies=(Allergy("milk"),))
    result = analyze_label(conn, "pirinç, zorbalin", profile)

    assert result.verdict == "caution"
    assert {w.severity for w in result.warnings} == {"medium"}
    assert all("Yapay zekâya göre" in w.message for w in result.warnings)


def test_unrecognized_term_stays_unknown_without_asking_again(conn):
    _save(conn, LabelExplanation("zorbalin", False, "", (), "a"))
    result = analyze_label(conn, "pirinç, zorbalin", _profile())

    assert result.verdict == "unknown"
    assert result.unasked == ()
    assert "tanıyamadı" in result.unknown[0].description


def test_own_data_wins_over_saved_explanation(conn):
    _save(conn, LabelExplanation("malt özütü", True, "Yanlış açıklama.", (), "a"))

    assert analyze_label(conn, "malt özütü", _profile("celiac")).verdict == "unsuitable"


def test_seeding_keeps_explanations(conn):
    _save(conn, LabelExplanation("zorbalin", True, "Kıvam verir.", ("milk",), "a"))
    seed_all(conn)

    assert label_repository.list_explanations(conn)["zorbalin"].tags == ("milk",)
