from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from besin_sinerji import service
from besin_sinerji.api.server import KEY_HEADER, create_app
from besin_sinerji.config import load_settings
from besin_sinerji.data.db import get_connection
from besin_sinerji.data.profile_repository import get_profile

KEY = "deneme-anahtari"
LENTIL = "Öğlen 1 kase mercimek çorbası, yarım limon ve 1 dilim tam buğday ekmeği"
PROFILE = {
    "age": 30,
    "sex": "female",
    "height_cm": 165,
    "weight_kg": 60,
    "activity_level": "low_active",
    "conditions": ["hypertension"],
    "allergies": [{"allergen": "tree_nut"}],
}


@pytest.fixture
def settings(tmp_path):
    base = load_settings(env_file=tmp_path / "olmayan.env")
    return dataclasses.replace(base, db_path=tmp_path / "deneme.db", gemini_api_key=None)


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings, KEY), headers={KEY_HEADER: KEY})


@pytest.fixture
def profile_id(client):
    return client.post("/profiles", json=PROFILE).json()["profile"]["id"]


def _chat(client, profile_id, text, save=False):
    answer = client.post("/meals/chat", json={"profile_id": profile_id, "text": text, "save": save})
    assert answer.status_code == 200
    return answer.json()


def test_status_tells_chat_setting(client):
    body = client.get("/status").json()
    assert body["chat_ai"] is False


def test_meal_card_matches_the_analysis(client, settings, profile_id):
    message = _chat(client, profile_id, LENTIL)
    with get_connection(settings.db_path) as conn:
        analysis = service.analyze_meal(conn, LENTIL, get_profile(conn, profile_id)).analysis
    card = message["card"]
    assert [f["name"].lower() for f in card["foods"]] == [i.label.lower() for i in analysis.meal.items]
    assert card["kcal"] == pytest.approx(analysis.comparison.energy.kcal)
    assert card["meal_time"] == "Öğle yemeği"
    assert any(p["direction"] == "supportive" for p in card["pairs"])
    assert len(card["top"]) <= 8
    assert message["saved"] is False
    assert {r["name"] for r in message["breakdown"]} <= {r["name"] for r in message["nutrients"]}


def test_allergy_warning_reaches_the_phone(client, profile_id):
    alerts = _chat(client, profile_id, "1 kase aşure")["card"]["alerts"]
    assert any("sert kabuklu" in a for a in alerts)


def test_unclear_meal_asks_instead_of_guessing(client, profile_id):
    message = _chat(client, profile_id, "bir tabak yemek yedim")
    assert message["card"] is None
    assert "Netleştirmem gerekenler" in message["text"]


def test_empty_and_too_long_meal_text(client, profile_id):
    assert client.post("/meals/chat", json={"profile_id": profile_id, "text": " "}).status_code == 422
    assert client.post("/meals/chat", json={"profile_id": profile_id, "text": "a" * 1001}).status_code == 422


def test_unsaved_meals_count_for_today_only_in_this_session(client, profile_id):
    empty = client.get(f"/profiles/{profile_id}/today").json()
    assert empty["meal_count"] == 0 and empty["gauge"] is None
    assert all(r["percent"] == 0 for r in empty["nutrients"])
    _chat(client, profile_id, LENTIL)
    day = client.get(f"/profiles/{profile_id}/today").json()
    assert day["meal_count"] == 1
    assert day["gauge"]["kcal"] > 0
    assert day["gaps"] and all(g["foods"] for g in day["gaps"])
    assert client.get(f"/profiles/{profile_id}/history").json() == []


def test_saved_meal_goes_to_history_and_is_not_counted_twice(client, profile_id):
    assert _chat(client, profile_id, LENTIL, save=True)["saved"] is True
    assert client.get(f"/profiles/{profile_id}/today").json()["meal_count"] == 1
    entries = client.get(f"/profiles/{profile_id}/history").json()
    assert len(entries) == 1
    assert entries[0]["text"] == LENTIL
    assert entries[0]["card"]["foods"]
    assert "Kaynaklar" in entries[0]["details"]


def test_history_delete_and_export(client, profile_id):
    for _ in range(2):
        _chat(client, profile_id, LENTIL, save=True)
    entries = client.get(f"/profiles/{profile_id}/history").json()
    assert client.delete(f"/profiles/{profile_id}/history/{entries[0]['id']}").json() == {"ok": True}
    assert client.delete(f"/profiles/{profile_id}/history/{entries[0]['id']}").status_code == 404
    exported = client.get(f"/profiles/{profile_id}/export").json()
    assert exported["profile"]["user_id"] == profile_id
    assert len(exported["meals"]) == 1
    assert client.delete(f"/profiles/{profile_id}/history").json() == {"deleted": 1}


def test_meal_of_another_profile_cannot_be_deleted(client, profile_id):
    _chat(client, profile_id, LENTIL, save=True)
    meal_id = client.get(f"/profiles/{profile_id}/history").json()[0]["id"]
    other = client.post("/profiles", json=PROFILE).json()["profile"]["id"]
    assert client.delete(f"/profiles/{other}/history/{meal_id}").status_code == 404
    assert len(client.get(f"/profiles/{profile_id}/history").json()) == 1


def test_profile_details(client, profile_id):
    body = client.get(f"/profiles/{profile_id}/details").json()
    assert body["energy"]["kcal_min"] < body["energy"]["kcal_max"]
    assert [c["name"] for c in body["conditions"]["items"]] == ["Yüksek tansiyon"]
    assert body["conditions"]["items"][0]["sources"]
    assert "kesin güvenli" in body["conditions"]["note"]


def test_pregnancy_shows_in_condition_panel(client):
    pid = client.post("/profiles", json={**PROFILE, "conditions": [], "life_stage": "pregnant"}).json()["profile"]["id"]
    names = [c["name"] for c in client.get(f"/profiles/{pid}/details").json()["conditions"]["items"]]
    assert names and all(names)


def test_deleting_profile_removes_everything(client, profile_id):
    _chat(client, profile_id, LENTIL, save=True)
    assert client.delete(f"/profiles/{profile_id}").json() == {"ok": True}
    for path in ("today", "history", "details", "export", "week", "week/pdf"):
        assert client.get(f"/profiles/{profile_id}/{path}").status_code == 404
    assert client.delete(f"/profiles/{profile_id}").status_code == 404


def test_chat_adds_meals_until_cleared(client, profile_id):
    _chat(client, profile_id, LENTIL)
    _chat(client, profile_id, LENTIL)
    assert client.get(f"/profiles/{profile_id}/today").json()["meal_count"] == 2
    assert client.delete(f"/meals/chat/{profile_id}").json() == {"ok": True}
    assert client.get(f"/profiles/{profile_id}/today").json()["meal_count"] == 0
    _chat(client, profile_id, LENTIL)
    assert client.get(f"/profiles/{profile_id}/today").json()["meal_count"] == 1


def test_clear_chat_deletes_only_the_meals_of_that_chat(client, settings, profile_id):
    _chat(client, profile_id, "Sabah 1 haşlanmış yumurta", save=True)
    restarted = TestClient(create_app(settings, KEY), headers={KEY_HEADER: KEY})
    _chat(restarted, profile_id, LENTIL, save=True)
    restarted.delete(f"/meals/chat/{profile_id}")
    assert restarted.get(f"/profiles/{profile_id}/today").json()["meal_count"] == 0
    entries = restarted.get(f"/profiles/{profile_id}/history").json()
    assert [e["text"] for e in entries] == ["Sabah 1 haşlanmış yumurta"]
    _chat(restarted, profile_id, LENTIL, save=True)
    assert restarted.get(f"/profiles/{profile_id}/today").json()["meal_count"] == 1


def test_clear_chat_works_after_a_meal_was_deleted_from_history(client, profile_id):
    _chat(client, profile_id, LENTIL, save=True)
    meal_id = client.get(f"/profiles/{profile_id}/history").json()[0]["id"]
    client.delete(f"/profiles/{profile_id}/history/{meal_id}")
    assert client.delete(f"/meals/chat/{profile_id}").json() == {"ok": True}


def test_message_without_food_is_not_saved(client, profile_id):
    assert _chat(client, profile_id, "merhaba", save=True)["saved"] is False
    assert client.get(f"/profiles/{profile_id}/history").json() == []


def test_today_lists_saved_and_unsaved_meals_by_slot(client, profile_id):
    _chat(client, profile_id, LENTIL, save=True)
    _chat(client, profile_id, "Sabah 1 haşlanmış yumurta")
    day = client.get(f"/profiles/{profile_id}/today").json()
    log = day["log"]
    slots = {s["code"]: s for s in log["slots"]}
    assert list(slots) == ["breakfast", "lunch", "dinner", "snack"]
    assert log["meal_count"] == day["meal_count"] == 2
    assert log["has_unsaved"] is True
    assert len(slots["lunch"]["foods"]) == 3 and len(slots["breakfast"]["foods"]) == 1
    assert slots["dinner"]["foods"] == []
    assert log["kcal"] == pytest.approx(day["kcal"])


def test_clear_chat_empties_the_meal_log(client, profile_id):
    _chat(client, profile_id, LENTIL, save=True)
    _chat(client, profile_id, LENTIL)
    client.delete(f"/meals/chat/{profile_id}")
    assert client.get(f"/profiles/{profile_id}/today").json()["log"]["meal_count"] == 0
    assert client.get(f"/profiles/{profile_id}/week").json()["meal_count"] == 0


def test_empty_week(client, profile_id):
    week = client.get(f"/profiles/{profile_id}/week").json()
    assert week["is_current"] and len(week["days"]) == 7
    assert [w["start"] for w in week["weeks"]] == [week["start"]]
    assert week["weeks"][0]["label"].startswith("Bu hafta")
    assert week["meal_count"] == 0
    assert client.get(f"/profiles/{profile_id}/week/pdf").status_code == 404


def test_week_report_and_files(client, profile_id):
    _chat(client, profile_id, LENTIL, save=True)
    _chat(client, profile_id, LENTIL)
    week = client.get(f"/profiles/{profile_id}/week").json()
    assert week["meal_count"] == 2 and week["logged_days"] == 1
    today = next(d for d in week["days"] if d["is_today"])
    assert [s["code"] for s in today["slots"]] == ["lunch"]
    assert week["kcal_total"] == pytest.approx(today["kcal"])
    assert week["nutrients"] and all(n["total"] and n["average"] for n in week["nutrients"])
    pdf = client.get(f"/profiles/{profile_id}/week/pdf", params={"start": week["start"]})
    assert pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf"
    csv = client.get(f"/profiles/{profile_id}/week/csv", params={"start": week["start"]})
    assert "Pazartesi" in csv.text or LENTIL in csv.text


def test_unknown_week_falls_back_to_the_current_one(client, profile_id):
    current = client.get(f"/profiles/{profile_id}/week").json()["start"]
    for start in ("2020-01-06", "9999-12-31"):
        assert client.get(f"/profiles/{profile_id}/week", params={"start": start}).json()["start"] == current
    assert client.get(f"/profiles/{profile_id}/week", params={"start": "dün"}).status_code == 422
    assert client.get(f"/profiles/{profile_id}/week/exe").status_code == 422


def test_health_note_hint_reaches_the_phone(client):
    saved = client.post("/profiles", json={**PROFILE, "health_context": "çölyak hastasıyım"}).json()["profile"]
    assert saved["note_conditions"] == ["Çölyak hastalığı"]
    assert client.get("/profiles").json()[0]["note_conditions"] == ["Çölyak hastalığı"]


def test_options_carry_the_disclaimer(client):
    assert "tanı veya tedavi" in client.get("/options").json()["disclaimer"]


@pytest.mark.parametrize(
    "method, path",
    [
        ("post", "/meals/chat"),
        ("delete", "/meals/chat/1"),
        ("get", "/profiles/1/today"),
        ("get", "/profiles/1/history"),
        ("get", "/profiles/1/week"),
        ("get", "/profiles/1/week/pdf"),
        ("delete", "/profiles/1/history"),
        ("get", "/profiles/1/export"),
        ("delete", "/profiles/1"),
    ],
)
def test_new_routes_need_the_key(settings, method, path):
    assert getattr(TestClient(create_app(settings, KEY)), method)(path).status_code == 401


def test_food_facts_reach_the_phone_with_their_drawings(client):
    body = client.get("/facts").json()
    assert len(body["slides"]) == 100
    assert {name for s in body["slides"] for name in s["art"]} == set(body["drawings"])
    assert all(d.startswith("<svg") for d in body["drawings"].values())
