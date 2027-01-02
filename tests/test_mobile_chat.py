from __future__ import annotations

import dataclasses
import json
import random
import re
import shutil

import pytest
from fastapi.testclient import TestClient
from google import genai
from google.genai import types

from besin_sinerji.api.server import KEY_HEADER, create_app
from besin_sinerji.assistant.agent import FALLBACK_NOTE, PARTIAL_NOTE, NutritionAssistant
from besin_sinerji.config import load_settings
from besin_sinerji.rules.checks import ALLERGEN_LABELS
from tests.mobile_runner import phone
from tests.test_mobile_day import MAN, PLAIN, PREGNANT, PROFILES, VEGAN, ready_db, tidy  # noqa: F401
from tests.test_mobile_gemini import MODELS, PROFILE, _camel, _error, google  # noqa: F401
from tests.test_mobile_meals import _difference as difference

PHONE_NOTES = {
    rf"_{re.escape(FALLBACK_NOTE)}( \(Gemini: [^)]*\))?_": (
        "_Şu an ayrıntılı yanıt hazırlayamadım; öğünü yalnızca tanıdığım yiyeceklerle hesapladım._"
    ),
    rf"_{re.escape(PARTIAL_NOTE)}_": (
        "_Açıklamayı zamanında hazırlayamadım; hesaplanan sonuçları doğrudan gösteriyorum._"
    ),
}
REPORTS = ("rapor", "gunlukDurum")
FOODS = (
    "yumurta", "zeytin", "çay", "mercimek çorbası", "kokoreç", "su", "çikolatalı poğaça", "peynirli omlet", "süt",
    "haşlanmış yumurta", "ev yapımı kek", "pilav", "tavuk", "ayran", "kahve", "MERCİMEK ÇORBASI", "yumurtayı", "ekmek",
    "bulgur pilavı", "zırtapoz", "kıymalı börek", "tarhana", "elma", "yogurt", "makarna", "salata", "şeker", "",
)  # fmt: skip


def _model(*parts):
    return 200, {"candidates": [{"content": {"role": "model", "parts": list(parts)}, "finishReason": "STOP"}]}


def _say(text):
    return _model({"text": "düşünce", "thought": True}, {"text": text, "thoughtSignature": "aW16YQ=="})


def _call(name, args, number="c1"):
    return {"functionCall": {"name": name, "args": args, "id": number}, "thoughtSignature": "aW16YQ=="}


def _meal(*items, action="yeni_ogun", when="lunch", **extra):
    return _model(_call("ogun_analiz_et", {"islem": action, "ogun_zamani": when, "kalemler": list(items), **extra}))


def _item(food, written=None, **amount):
    return {"gida": food, "yazilan": food if written is None else written, **amount}


@pytest.fixture
def both(google, tmp_path, ready_db):  # noqa: F811
    shutil.copy(ready_db, tmp_path / "deneme.db")
    options = types.HttpOptions(base_url=google.url, timeout=20000, retry_options=types.HttpRetryOptions(attempts=1))
    client = genai.Client(api_key="deneme", http_options=options)
    settings = load_settings(env_file=tmp_path / "olmayan.env")
    settings = dataclasses.replace(settings, db_path=tmp_path / "deneme.db", gemini_api_key=None)
    app = create_app(settings, "a", assistant=NutritionAssistant(client, MODELS, (0, 0)))
    computer = TestClient(app, headers={KEY_HEADER: "a"})
    gemini = {"key": "deneme", "baseUrl": google.url, "retryDelaysMs": [0, 0]}

    def run(messages, replies, compare_text=True):
        google.calls, google.replies = [], list(replies)
        for profile in PROFILES:
            computer.post("/profiles", json=profile)
        expected = []
        for number, text in messages:
            body = {"profile_id": number, "text": text, "save": number % 2 == 0}
            expected.append(_with_phone_notes(computer.post("/meals/chat", json=body).json()))
            expected.append(computer.get(f"/profiles/{number}/today").json())
        asked, left = google.calls, len(google.replies)
        google.calls, google.replies = [], list(replies)
        calls = [["saveProfile", p] for p in PROFILES]
        for number, text in messages:
            calls += [["sendMeal", number, text, number % 2 == 0, gemini], ["today", number]]
        actual = phone(calls)[len(PROFILES) :]
        for want, got in zip(expected, actual, strict=True):
            want, got = tidy({"ok": want}), tidy(got)
            if not compare_text:
                want["ok"].pop("text", None), got["ok"].pop("text", None)
            assert got == want, difference(want, got)
        assert len(google.replies) == left
        assert len(google.calls) == len(asked)
        for (want_path, _, want), (got_path, key, got) in zip(asked, google.calls):
            assert got_path.split("/models/")[1] == want_path.split("/models/")[1]
            assert key == "deneme"
            want, got = _comparable(want), _comparable(got)
            assert got == want, difference(want, got)
        return [a["ok"] for a in actual], [body for _, _, body in google.calls]

    return run


def _with_phone_notes(reply):
    for note, phone_note in PHONE_NOTES.items():
        if reply.get("text"):
            reply["text"] = re.sub(note, phone_note, reply["text"])
    return reply


def _comparable(body):
    body = _camel(json.loads(json.dumps(body)))
    prompt = body.pop("systemInstruction")["parts"][0]["text"]
    assert prompt.startswith("Sen Türkçe konuşan")
    for content in body["contents"]:
        for part in content["parts"]:
            response = part.get("functionResponse", {}).get("response", {})
            for key in REPORTS:
                if key in response:
                    response[key] = _without_profile_notes(response[key])
    return tidy(body)


def _without_profile_notes(report):
    kept = [p for p in report.split("\n\n") if not re.match(r"\*\*(Dikkat edilmesi|Profiline özel|Kaynaklar)", p)]
    lines = [line for part in kept for line in part.split("\n")]
    return [line for line in lines if not re.search("Sağlık durumun için|sağlık durumuna göre", line)]


def test_plain_conversation_matches(both):
    replies = [
        _meal(_item("yumurta", "iki yumurta", miktar=2, olcu="adet"), _item("kokoreç", "yarım kokoreç", miktar=0.5)),
        _meal(_item("yumurta", miktar=2, olcu="adet"), bilinmeyenler=["yarım kokoreç"]),
        _say("Öğününü hesapladım."),
        _meal(_item("ayran", "bir bardak ayran", miktar=1, olcu="bardak"), action="ekle", when="unknown"),
        _say("Ayranı ekledim."),
        _meal(_item("yumurta", "üç yumurta", miktar=3, olcu="adet"), action="duzelt", cikarilanlar=["ayran"]),
        _say("Düzelttim."),
        _model(_call("gunluk_durum", {})),
        _say("Bugün C vitamini eksik."),
        _meal(action="duzelt", cikarilanlar=["yumurta"]),
        _say("Geçmişten silebilirsin."),
        _say(""),
    ]
    texts = [
        "öğlen iki yumurta, yarım kokoreç",
        "bir bardak ayran da ekle",
        "üç yumurtaydı, ayran yoktu",
        "ne eksik?",
        "yumurtayı da çıkar",
        "hmm",
    ]
    actual, _ = both([(5, text) for text in texts], replies)
    assert [a["text"] for a in actual[::2]][:2] == ["Öğününü hesapladım.", "Ayranı ekledim."]


@pytest.mark.parametrize("seed", range(4))
def test_random_tool_calls_match(both, seed):
    rng = random.Random(seed)
    units = ["adet", "tane", "bardak", "kase", "dilim", "porsiyon", "uydurma", "Su Bardağı", "gram", "ml", ""]

    def item():
        food = rng.choice(FOODS)
        found = _item(food, rng.choice([food, f"yarım {food}", f"150 gr {food}", f"biraz {food}", f"2 dilim {food}", ""]))
        if rng.random() < 0.6:
            found["miktar"] = rng.choice([0.5, 1, 2, 3.5, 0])
        if rng.random() < 0.6:
            found["olcu"] = rng.choice(units)
        if rng.random() < 0.3:
            found["gram"] = rng.choice([40, 150, 200.5])
        if rng.random() < 0.3:
            found["food_id"] = rng.choice([1, 25, 300, 999999, "12"])
        return found

    messages, replies = [], []
    for _ in range(18):
        number = rng.randint(1, len(PROFILES))
        messages.append((number, rng.choice(["yumurta yedim", "2 ayran", "bunu da ekle", "çay ve ekmek", "ne yesem"])))
        for _ in range(rng.randint(0, 3)):
            calls = []
            for order in range(rng.randint(1, 2)):
                args = {
                    "islem": rng.choice(["yeni_ogun", "ekle", "duzelt"]),
                    "ogun_zamani": rng.choice(["breakfast", "lunch", "dinner", "unknown", "brunch"]),
                    "kalemler": [item() for _ in range(rng.randint(0, 4))],
                    "cikarilanlar": rng.sample(FOODS, rng.randint(0, 2)),
                    "bilinmeyenler": rng.sample(["a", "b ", ""], 1),
                }
                name, args = rng.choice(
                    [("ogun_analiz_et", args)] * 4
                    + [("gida_ara", {"sorgu": rng.choice(FOODS)}), ("gunluk_durum", {}), ("uydurma", {"x": 1})]
                )
                calls.append(_call(name, args, f"c{order}"))
            replies.append(_model(*calls))
        replies.append(_say("Tamam."))
    both(messages, replies, compare_text=False)


@pytest.mark.parametrize(
    "replies",
    [
        [_error(429), _error(429)],
        [_error(503)] * 6,
        [_error(500), _error(500), _say("Merhaba.")],
        [_error(504), _error(503), _say("Merhaba.")],
        [_error(400)],
        [_meal(_item("yumurta", miktar=2)), _error(429), _error(429)],
        [_meal(_item("yumurta", miktar=2)), _error(503), _error(503), _error(503), _say("Merhaba.")],
        [_model(_call("gida_ara", {"sorgu": "çay"}))] * 6,
        [_meal(_item("yumurta", miktar=2))] * 6,
        [(200, {"candidates": []})],
    ],
)
def test_failures_match(both, replies):
    both([(5, "2 yumurta ve 1 ayran")], replies)


def test_rejected_key_is_explained(google):  # noqa: F811
    google.calls, google.replies = [], [_error(400, "API_KEY_INVALID")]
    gemini = {"key": "deneme", "baseUrl": google.url}
    reply = phone([["saveProfile", PLAIN], ["sendMeal", 1, "2 yumurta", False, gemini]])[1]["ok"]
    assert "anahtarını kabul etmedi" in reply["text"]
    assert reply["card"]["food_count"] == 1
    assert len(google.calls) == 1


@pytest.mark.parametrize("profile", [PROFILE, VEGAN, PREGNANT, MAN])
def test_health_information_stays_on_phone(google, profile):  # noqa: F811
    profile = {**profile, "health_context": "sigara içiyorum, Kumadin kullanıyorum"}
    foods = ("süt", "ekmek", "tavuk", "ıspanak", "somon", "şeker", "muz", "ceviz", "kahve", "karaciğer")
    meal = _meal(*(_item(food, miktar=1, olcu="porsiyon") for food in foods))
    google.calls, google.replies = [], [meal, _model(_call("gunluk_durum", {})), _say("Hesapladım.")]
    gemini = {"key": "deneme", "baseUrl": google.url}
    results = phone([["options"], ["saveProfile", profile], ["sendMeal", 1, "öğle yemeğim", False, gemini]])
    assert results[2]["ok"]["card"]["alerts"]
    sent = json.dumps([body["contents"] for _, _, body in google.calls], ensure_ascii=False).lower()
    names = [c["name"].lower() for c in results[0]["ok"]["conditions"]]
    private = [*names, "profilinde", "alerjin", "intolerans kayıtlı", "gebe", "hamile", "sigara", "kumadin", "vejetaryen"]
    assert [word for word in private if word in sent] == []
    assert not re.search(rf"({'|'.join(ALLERGEN_LABELS.values())}) içer", sent)


def test_uncounted_food_still_warns(google):  # noqa: F811
    google.calls = []
    google.replies = [_meal(_item("süt", "biraz süt")), _say("Miktarını yazar mısın?")]
    gemini = {"key": "deneme", "baseUrl": google.url}
    reply = phone([["saveProfile", PROFILE], ["sendMeal", 1, "biraz süt", False, gemini]])[1]["ok"]
    assert reply["card"] is None
    assert reply["text"].startswith("Miktarını yazar mısın?")
    assert "süt proteini" in reply["text"]


def test_unknown_food_is_answered_by_gemini(google):  # noqa: F811
    answer = "- **Zırtapoz:** yaklaşık 300 kcal. Günlük toplamına eklenmedi."
    google.calls, google.replies = [], [_meal(bilinmeyenler=["zırtapoz"]), _say(answer)]
    gemini = {"key": "deneme", "baseUrl": google.url}
    reply = phone([["saveProfile", PLAIN], ["sendMeal", 1, "1 zırtapoz", True, gemini]])[1]["ok"]
    assert reply == {"text": answer, "card": None, "saved": False}
    assert "4. maddedeki" in json.dumps(google.calls[0][2], ensure_ascii=False)


def test_failure_note_does_not_mention_gemini(google):  # noqa: F811
    google.calls, google.replies = [], [_error(429), _error(429)]
    gemini = {"key": "deneme", "baseUrl": google.url, "retryDelaysMs": [0, 0]}
    reply = phone([["saveProfile", PLAIN], ["sendMeal", 1, "2 yumurta", False, gemini]])[1]["ok"]
    assert reply["card"]["food_count"] == 1
    assert not re.search("gemini|sohbet asistan", reply["text"], re.IGNORECASE)
