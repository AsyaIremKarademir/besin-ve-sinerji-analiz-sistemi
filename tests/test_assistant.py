from __future__ import annotations

import pytest
from google.genai import errors, types

from besin_sinerji import service
from besin_sinerji.assistant import agent
from besin_sinerji.assistant.agent import NutritionAssistant, answer
from besin_sinerji.assistant.tools import build_parse, resolve_items, search_foods
from besin_sinerji.config import load_settings
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.text.matching import FoodIndex

PROFILE = UserProfile(
    age=30,
    sex="female",
    height_cm=165.0,
    weight_kg=60.0,
    activity_level="low_active",
    allergies=(Allergy("milk"),),
)
TEXT = "bu sabah bir yumurta, 3 4 tane zeytin, yarım kokoreç, bir bardak çay içtim"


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


@pytest.fixture
def index(seeded):
    return FoodIndex.from_connection(seeded)


def food_id(index: FoodIndex, name: str) -> int:
    return next(fid for fid, n in index.names.items() if n == name)


def call_response(*calls: tuple[str, dict]) -> types.GenerateContentResponse:
    parts = [types.Part(function_call=types.FunctionCall(name=name, args=args, id=f"c{i}")) for i, (name, args) in enumerate(calls)]
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(role="model", parts=parts))])


def text_response(text: str) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text=text)]))]
    )


class FakeModels:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def generate_content(self, *, model, contents, config):
        self.requests.append(list(contents))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class FakeClient:
    def __init__(self, responses):
        self.models = FakeModels(responses)


def tool_results(request: list[types.Content]) -> list[dict]:
    return [p.function_response.response for c in request for p in c.parts or [] if p.function_response]


def test_search_finds_exact_food_first(index):
    results = search_foods(index, "zeytin")
    assert results[0]["ad"] == "siyah zeytin"
    assert "adet" in results[0]["olculer"]


def test_search_handles_turkish_characters_and_suffix(index):
    assert search_foods(index, "MERCİMEK ÇORBASI")[0]["ad"] == "mercimek çorbası"
    assert search_foods(index, "yumurtayı")[0]["ad"] == "yumurta"


def test_search_returns_empty_for_unknown_food(index):
    assert search_foods(index, "kokoreç") == []
    assert search_foods(index, "   ") == []


def test_build_parse_resolves_half_and_range_quantities(index):
    parse = build_parse(
        index,
        TEXT,
        "breakfast",
        [
            {"food_id": food_id(index, "yumurta"), "yazilan": "bir yumurta", "miktar": 1, "olcu": "adet"},
            {"food_id": food_id(index, "siyah zeytin"), "yazilan": "3 4 tane zeytin", "miktar": 3.5, "olcu": "tane"},
            {"food_id": food_id(index, "çay"), "yazilan": "bir bardak çay", "miktar": 1, "olcu": "bardak"},
        ],
        ["yarım kokoreç"],
    )
    olive = parse.items[1]
    assert parse.meal_time == "breakfast"
    assert olive.unit == "adet"
    assert olive.amount_g == pytest.approx(3.5 * index.portions[olive.food_id]["adet"])
    assert all(i.amount_g for i in parse.items)
    assert parse.unrecognized == ("yarım kokoreç",)


def test_build_parse_prefers_grams(index):
    parse = build_parse(index, "150 g yoğurt", "snack", [{"food_id": food_id(index, "yoğurt"), "yazilan": "150 g yoğurt", "gram": 150}])
    assert parse.items[0].amount_g == 150
    assert parse.items[0].portion_status == "given"


def test_build_parse_rejects_unknown_food_id(index):
    with pytest.raises(ValueError, match="gida_ara"):
        build_parse(index, "x", "lunch", [{"food_id": 999999, "yazilan": "x"}])


def test_build_parse_falls_back_to_unknown_meal_time(index):
    assert build_parse(index, "x", "brunch", []).meal_time == "unknown"


def test_assistant_runs_tools_and_returns_model_text(conn, index):
    egg, olive, tea = food_id(index, "yumurta"), food_id(index, "siyah zeytin"), food_id(index, "çay")
    client = FakeClient(
        [
            call_response(("gida_ara", {"sorgu": "yumurta"}), ("gida_ara", {"sorgu": "zeytin"}), ("gida_ara", {"sorgu": "kokoreç"})),
            call_response(
                (
                    "ogun_analiz_et",
                    {
                        "ogun_zamani": "breakfast",
                        "kalemler": [
                            {"food_id": egg, "yazilan": "bir yumurta", "miktar": 1, "olcu": "adet"},
                            {"food_id": olive, "yazilan": "3 4 tane zeytin", "miktar": 3.5, "olcu": "adet"},
                            {"food_id": tea, "yazilan": "bir bardak çay", "miktar": 1, "olcu": "su bardağı"},
                        ],
                        "bilinmeyenler": ["yarım kokoreç"],
                    },
                )
            ),
            text_response("Güzel bir kahvaltı! Kokoreç veri tabanımda olmadığı için hesaba katılmadı."),
        ]
    )
    reply = NutritionAssistant(client, "test-model").reply(conn, PROFILE, TEXT)

    assert reply.text.startswith("Güzel bir kahvaltı")
    assert not reply.fallback
    assert len(reply.analyses) == 1
    assert {i.food_name for i in reply.latest.analysis.parse.items} == {"yumurta", "siyah zeytin", "çay"}
    search_results = tool_results(client.models.requests[1])
    assert search_results[2]["sonuclar"] == []
    payload = tool_results(client.models.requests[2])[-1]
    assert "rapor" in payload and "kcal" in payload["rapor"]
    assert any("kokoreç" in w for w in payload["netlestirilecekler"])
    assert reply.history[0].role == "user"
    assert reply.history[-1].parts[0].text == reply.text


def test_assistant_reports_tool_errors_back_to_model(conn):
    client = FakeClient(
        [
            call_response(("ogun_analiz_et", {"ogun_zamani": "lunch", "kalemler": [{"food_id": 999999, "yazilan": "x"}]})),
            text_response("Bu gıdayı bulamadım."),
        ]
    )
    reply = NutritionAssistant(client, "test-model").reply(conn, PROFILE, "x yedim")
    assert reply.analyses == []
    assert "hata" in tool_results(client.models.requests[1])[0]


def test_assistant_keeps_history_between_turns(conn):
    client = FakeClient([text_response("Merhaba!"), text_response("Tabii.")])
    assistant = NutritionAssistant(client, "test-model")
    first = assistant.reply(conn, PROFILE, "merhaba")
    assistant.reply(conn, PROFILE, "teşekkürler", first.history)
    assert [c.role for c in client.models.requests[1]] == ["user", "model", "user"]


def test_assistant_stops_after_step_limit(conn):
    client = FakeClient([call_response(("gida_ara", {"sorgu": "çay"}))] * agent.MAX_STEPS)
    reply = NutritionAssistant(client, "test-model").reply(conn, PROFILE, "çay")
    assert reply.text == agent.STEP_LIMIT_REPLY


def test_answer_without_assistant_uses_rule_based_parser(conn):
    reply = answer(conn, PROFILE, "1 bardak çay", None)
    assert reply.fallback
    assert reply.latest.analysis.parse.items[0].food_name == "çay"


def test_answer_falls_back_when_api_fails(conn):
    failing = FakeClient([errors.APIError(503, {"error": {"message": "unavailable", "status": "UNAVAILABLE"}})])
    reply = answer(conn, PROFILE, "1 bardak çay", NutritionAssistant(failing, "test-model", retry_delays=()))
    assert reply.fallback
    assert reply.text.startswith(f"_{agent.FALLBACK_NOTE}_")
    assert "gemini" not in reply.text.lower()


def test_assistant_saves_analysis_when_requested(conn, index):
    saved_profile = service.save_profile(conn, PROFILE)
    client = FakeClient(
        [
            call_response(("ogun_analiz_et", {"ogun_zamani": "snack", "kalemler": [{"food_id": food_id(index, "çay"), "yazilan": "çay", "miktar": 1}]})),
            text_response("Kaydettim."),
        ]
    )
    reply = NutritionAssistant(client, "test-model").reply(conn, saved_profile, "bir çay içtim", save=True)
    assert reply.latest.saved
    assert service.history(conn, saved_profile.user_id)[0].meal.raw_text == "bir çay içtim"


def test_from_settings_requires_key(clean_env, monkeypatch):
    assert NutritionAssistant.from_settings(load_settings(env_file=clean_env)) is None
    monkeypatch.setenv("GEMINI_API_KEY", "gizli-gemini-anahtari")
    monkeypatch.setenv("GEMINI_MODEL", "deneme-model")
    settings = load_settings(env_file=clean_env)
    assistant = NutritionAssistant.from_settings(settings)
    assert assistant is not None and assistant.models == ("deneme-model",)
    assert "gizli-gemini-anahtari" not in repr(settings)


def overloaded() -> errors.APIError:
    return errors.ServerError(503, {"error": {"message": "high demand", "status": "UNAVAILABLE"}})


class RecordingModels(FakeModels):
    def __init__(self, responses):
        super().__init__(responses)
        self.models = []

    def generate_content(self, *, model, contents, config):
        self.models.append(model)
        return super().generate_content(model=model, contents=contents, config=config)


def test_assistant_retries_and_switches_to_fallback_model(conn):
    client = FakeClient([])
    client.models = RecordingModels([overloaded(), overloaded(), text_response("Merhaba!")])
    assistant = NutritionAssistant(client, ["birinci", "ikinci"], retry_delays=(0,))
    assert assistant.reply(conn, PROFILE, "merhaba").text == "Merhaba!"
    assert client.models.models == ["birinci", "birinci", "ikinci"]


def test_assistant_does_not_retry_client_errors(conn):
    client = FakeClient([errors.ClientError(400, {"error": {"message": "bad", "status": "INVALID_ARGUMENT"}})])
    with pytest.raises(errors.ClientError):
        NutritionAssistant(client, ["birinci", "ikinci"], retry_delays=(0,)).reply(conn, PROFILE, "merhaba")


def test_from_settings_limits_request_time(clean_env, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "anahtar")
    created = {}
    monkeypatch.setattr(agent.genai, "Client", lambda **kwargs: created.update(kwargs))
    NutritionAssistant.from_settings(load_settings(env_file=clean_env))
    assert created["http_options"].timeout == agent.REQUEST_TIMEOUT_SECONDS * 1000


@pytest.mark.parametrize("error", [error("zaman aşımı") for error in agent.TRANSPORT_ERRORS])
def test_timeout_switches_model_without_retry(conn, error):
    client = FakeClient([])
    client.models = RecordingModels([error, call_response(("gida_ara", {"sorgu": "çay"})), text_response("Merhaba!")])
    assistant = NutritionAssistant(client, ["birinci", "ikinci"], retry_delays=(0, 0))
    assert assistant.reply(conn, PROFILE, "merhaba").text == "Merhaba!"
    assert client.models.models == ["birinci", "ikinci", "ikinci"]


def test_reply_stops_calling_models_after_deadline(conn, monkeypatch):
    monkeypatch.setattr(agent, "REPLY_DEADLINE_SECONDS", 0)
    client = FakeClient([])
    client.models = RecordingModels([text_response("Geç kaldım")])
    reply = answer(conn, PROFILE, "1 bardak çay", NutritionAssistant(client, "test-model"))
    assert client.models.models == []
    assert reply.fallback and reply.text.startswith(f"_{agent.FALLBACK_NOTE}_")


def test_analysis_is_kept_when_explanation_times_out(conn):
    saved_profile = service.save_profile(conn, PROFILE)
    client = FakeClient(
        [
            call_response(("ogun_analiz_et", {"ogun_zamani": "snack", "kalemler": [{"gida": "yumurta", "yazilan": "iki yumurta", "miktar": 2, "olcu": "adet"}]})),
            TimeoutError(),
        ]
    )
    reply = answer(conn, saved_profile, "iki yumurta", NutritionAssistant(client, "test-model"), save=True)
    assert reply.fallback
    assert reply.text.startswith(f"_{agent.PARTIAL_NOTE}_")
    assert reply.latest.analysis.text in reply.text
    assert reply.latest.saved
    assert len(service.history(conn, saved_profile.user_id)) == 1


def test_from_settings_reads_model_list(clean_env, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "anahtar")
    monkeypatch.setenv("GEMINI_MODEL", "model-a, model-b")
    assistant = NutritionAssistant.from_settings(load_settings(env_file=clean_env))
    assert assistant.models == ("model-a", "model-b")


def test_resolve_items_matches_names_and_reports_unknown(index):
    items, unresolved = resolve_items(
        index,
        [
            {"gida": "Yumurta", "yazilan": "bir yumurta", "miktar": 1},
            {"gida": "kokoreç", "yazilan": "yarım kokoreç", "miktar": 0.5},
            {"food_id": food_id(index, "çay"), "gida": "çay", "yazilan": "çay"},
        ],
    )
    assert [i["food_id"] for i in items] == [food_id(index, "yumurta"), food_id(index, "çay")]
    assert unresolved == [{"yazilan": "yarım kokoreç", "gida": "kokoreç", "adaylar": []}]


def test_resolve_items_prefers_name_over_wrong_food_id(index):
    items, unresolved = resolve_items(index, [{"food_id": food_id(index, "barbunya"), "gida": "ayran", "yazilan": "1 su bardağı ayran"}])
    assert items[0]["food_id"] == food_id(index, "ayran")
    assert unresolved == []


@pytest.mark.parametrize(
    ("written", "expected"),
    [("1 kase mercimek çorbası", 250.0), ("150 g mercimek çorbası", 150.0), ("150gr mercimek çorbası", 150.0), ("150 ml mercimek çorbası", 150.0)],
)
def test_grams_are_used_only_when_user_wrote_them(index, written, expected):
    item = {"food_id": food_id(index, "mercimek çorbası"), "yazilan": written, "miktar": 1, "olcu": "kase", "gram": 150}
    assert build_parse(index, written, "lunch", [item]).items[0].amount_g == expected


def test_assistant_switches_model_on_deadline_exceeded(conn):
    expired = errors.ServerError(504, {"error": {"message": "expired", "status": "DEADLINE_EXCEEDED"}})
    client = FakeClient([])
    client.models = RecordingModels([expired, text_response("Merhaba!")])
    NutritionAssistant(client, ["birinci", "ikinci"], retry_delays=(0, 0)).reply(conn, PROFILE, "merhaba")
    assert client.models.models == ["birinci", "ikinci"]


def test_resolve_items_offers_candidates_for_inexact_names(index):
    items, unresolved = resolve_items(index, [{"gida": "peynirli noodle", "yazilan": "peynirli noodle"}])
    assert items == []
    assert "beyaz peynir" in [c["ad"] for c in unresolved[0]["adaylar"]]


def test_assistant_analyzes_by_name_in_one_call_and_saves_once(conn, index):
    saved_profile = service.save_profile(conn, PROFILE)
    client = FakeClient(
        [
            call_response(
                (
                    "ogun_analiz_et",
                    {
                        "ogun_zamani": "breakfast",
                        "kalemler": [
                            {"gida": "yumurta", "yazilan": "bir yumurta", "miktar": 1, "olcu": "adet"},
                            {"gida": "siyah zeytin", "yazilan": "3 4 tane zeytin", "miktar": 3.5, "olcu": "tane"},
                            {"gida": "kokoreç", "yazilan": "yarım kokoreç", "miktar": 0.5},
                        ],
                    },
                )
            ),
            call_response(
                (
                    "ogun_analiz_et",
                    {
                        "ogun_zamani": "breakfast",
                        "kalemler": [
                            {"gida": "yumurta", "yazilan": "bir yumurta", "miktar": 1, "olcu": "adet"},
                            {"gida": "siyah zeytin", "yazilan": "3 4 tane zeytin", "miktar": 3.5, "olcu": "tane"},
                        ],
                        "bilinmeyenler": ["yarım kokoreç"],
                    },
                )
            ),
            text_response("Hesapladım."),
        ]
    )
    reply = NutritionAssistant(client, "test-model").reply(conn, saved_profile, TEXT, save=True)
    first = tool_results(client.models.requests[1])[-1]
    assert first["eslesmeyenler"][0]["gida"] == "kokoreç"
    assert any("kokoreç" in w for w in first["netlestirilecekler"])
    assert len(reply.analyses) == 2 and reply.latest.saved and not reply.analyses[0].saved
    assert len(service.history(conn, saved_profile.user_id)) == 1


def test_report_and_breakdown_show_each_food_contribution(conn, index):
    parse = build_parse(
        index,
        "kahvaltı",
        "breakfast",
        [
            {"food_id": food_id(index, "yumurta"), "yazilan": "yumurta", "miktar": 2, "olcu": "adet"},
            {"food_id": food_id(index, "siyah zeytin"), "yazilan": "zeytin", "miktar": 4, "olcu": "adet"},
        ],
    )
    analysis = service.analyze_parsed(conn, parse, PROFILE).analysis
    assert "kaynakları: yumurta" in analysis.text
    rows = service.breakdown_rows(analysis)
    protein = next(r for r in rows if r["Besin ögesi"] == "Protein")
    egg_column = next(k for k in protein if k.startswith("yumurta ("))
    olive_column = next(k for k in protein if k.startswith("siyah zeytin ("))
    assert protein[egg_column] + protein[olive_column] == pytest.approx(protein["Toplam"], abs=0.02)


@pytest.mark.parametrize(
    ("name", "item", "expected"),
    [
        ("kaşarlı tost", {"yazilan": "1 kaşarlı tost"}, 105.0),
        ("kaşarlı tost", {"yazilan": "kaşarlı tost"}, 105.0),
        ("ayran", {"yazilan": "1 bardak ayran"}, 200.0),
        ("ayran", {"yazilan": "ayran", "miktar": 2}, 400.0),
        ("çay", {"yazilan": "çay", "miktar": 1}, 100.0),
        ("çay", {"yazilan": "1 bardak çay"}, 100.0),
        ("az yağlı süt", {"yazilan": "az yağlı süt"}, 200.0),
        ("sucuklu yumurta", {"yazilan": "1 tava sucuklu yumurta"}, 260.0),
        ("sucuklu yumurta", {"yazilan": "1 tava sucuklu yumurta", "miktar": 1, "olcu": "tava"}, 260.0),
        ("tavuk dürüm", {"yazilan": "1 dürüm tavuk", "miktar": 1, "olcu": "dürüm"}, 280.0),
    ],
)
def test_missing_unit_falls_back_to_written_or_standard_portion(index, name, item, expected):
    parsed = build_parse(index, "x", "lunch", [{"food_id": food_id(index, name), **item}]).items[0]
    assert parsed.amount_g == expected
    assert parsed.portion_status == "estimated"
    assert parsed.portion_note


@pytest.mark.parametrize(
    ("name", "item"),
    [
        ("beyaz peynir", {"yazilan": "biraz beyaz peynir"}),
        ("mercimek çorbası", {"yazilan": "1 tencere mercimek çorbası", "miktar": 1, "olcu": "tencere"}),
        ("zeytinyağı", {"yazilan": "zeytinyağı"}),
        ("beyaz ekmek", {"yazilan": "3 ekmek", "miktar": 3}),
    ],
)
def test_unclear_amount_is_still_asked(index, name, item):
    parse = build_parse(index, "x", "lunch", [{"food_id": food_id(index, name), **item}])
    assert parse.items[0].amount_g is None
    assert parse.needs_clarification


def test_unknown_food_is_answered_by_assistant(conn):
    answer_text = "- **Zırtapoz:** yaklaşık 300 kcal. Günlük toplamına eklenmedi."
    client = FakeClient(
        [
            call_response(("ogun_analiz_et", {"islem": "yeni_ogun", "ogun_zamani": "snack", "kalemler": [], "bilinmeyenler": ["zırtapoz"]})),
            text_response(answer_text),
        ]
    )
    reply = answer(conn, PROFILE, "1 zırtapoz", NutritionAssistant(client, "test-model"))
    assert reply.text == answer_text
    assert not reply.fallback
    assert not reply.latest.analysis.meal.items
