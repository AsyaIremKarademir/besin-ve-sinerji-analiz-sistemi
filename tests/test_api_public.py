from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from besin_sinerji.api import server
from besin_sinerji.api.access import RateLimiter
from besin_sinerji.api.server import KEY_HEADER, create_app
from besin_sinerji.assistant.label_explainer import LimitReachedError
from besin_sinerji.config import load_settings
from besin_sinerji.data.db import get_connection

MEAL = "Öğlen 1 kase mercimek çorbası"
PROFILE = {"age": 30, "sex": "female", "height_cm": 165, "weight_kg": 60, "activity_level": "low_active"}


class FakeReader:
    def read(self, photo, reserve):
        if not reserve():
            raise LimitReachedError("Hak bitti")
        return "Şeker, tuz"


@pytest.fixture(scope="module")
def settings(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sunucu")
    base = load_settings(env_file=folder / "olmayan.env")
    return dataclasses.replace(base, db_path=folder / "deneme.db", gemini_api_key=None)


@pytest.fixture
def app(settings):
    with get_connection(settings.db_path) as conn:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'Device'").fetchone():
            for table in ("DeviceRequestCount", "Device", "UserProfile"):
                conn.execute(f"DELETE FROM {table}")
    return create_app(settings, None, reader=FakeReader(), public=True)


def _phone(app):
    token = TestClient(app).post("/devices").json()["token"]
    return TestClient(app, headers={KEY_HEADER: token})


def _profile(phone):
    return phone.post("/profiles", json=PROFILE).json()["profile"]["id"]


def _photo(phone):
    return phone.post("/label/read", files={"photo": ("e.jpg", b"x", "image/jpeg")})


@pytest.mark.parametrize("key", [None, "", "yanlis", "şey".encode()])
def test_only_health_and_registration_are_open(app, key):
    client = TestClient(app, headers={} if key is None else {KEY_HEADER: key})
    assert client.get("/health").json() == {"ok": True}
    for path in ("/status", "/profiles", "/options", "/docs", "/openapi.json", "/yok", "/devices"):
        assert client.get(path).status_code == 401


def test_local_server_has_no_registration(settings):
    client = TestClient(create_app(settings, "anahtar"), headers={KEY_HEADER: "anahtar"})
    assert client.post("/devices", content=b"").status_code == 404


def test_token_is_not_stored_as_text(app, settings):
    token = TestClient(app).post("/devices").json()["token"]
    with get_connection(settings.db_path) as conn:
        assert token not in [r["token_hash"] for r in conn.execute("SELECT token_hash FROM Device")]


def test_phones_see_only_their_own_profiles(app):
    first, second = _phone(app), _phone(app)
    mine, other = _profile(first), _profile(second)
    assert [p["id"] for p in first.get("/profiles").json()] == [mine]
    assert [p["id"] for p in second.get("/profiles").json()] == [other]


def test_every_profile_route_refuses_another_phone(app):
    owner, stranger = _phone(app), _phone(app)
    pid = _profile(owner)
    owner.post("/meals/chat", json={"profile_id": pid, "text": MEAL, "save": True})
    meal_id = owner.get(f"/profiles/{pid}/history").json()[0]["id"]
    checked = 0
    for route in app.routes:
        if "{profile_id}" not in route.path:
            continue
        path = route.path.format(profile_id=pid, meal_id=meal_id, kind="pdf")
        for method in route.methods:
            body = {"json": PROFILE} if method == "PUT" else {}
            assert stranger.request(method, path, **body).status_code == 404, (method, path)
            checked += 1
    assert checked >= 11
    for path, extra in (("/meals/chat", {}), ("/label/check", {}), ("/label/explain", {})):
        answer = stranger.post(path, json={"profile_id": pid, "text": MEAL, **extra})
        assert answer.status_code in (404, 503), path
    assert owner.get(f"/profiles/{pid}/today").json()["meal_count"] == 1
    assert len(owner.get(f"/profiles/{pid}/history").json()) == 1


def test_profile_limit(app, monkeypatch):
    monkeypatch.setattr(server, "PROFILES_PER_DEVICE", 1)
    phone = _phone(app)
    pid = _profile(phone)
    assert phone.post("/profiles", json=PROFILE).status_code == 409
    assert phone.delete(f"/profiles/{pid}").status_code == 200
    assert phone.post("/profiles", json=PROFILE).status_code == 201


def test_registration_limit(app, monkeypatch):
    monkeypatch.setattr(server, "DEVICES_PER_DAY", 1)
    client = TestClient(app)
    assert client.post("/devices").status_code == 201
    assert client.post("/devices").status_code == 429


def test_photo_limits_per_phone_and_in_total(app, monkeypatch):
    monkeypatch.setattr(server, "LABELS_PER_DEVICE", 2)
    monkeypatch.setattr(server, "DAILY_REQUEST_LIMIT", 3)
    first, second = _phone(app), _phone(app)
    assert [_photo(first).status_code for _ in range(3)] == [200, 200, 429]
    assert first.get("/status").json()["requests_left"] == 0
    assert second.get("/status").json()["requests_left"] == 1
    assert [_photo(second).status_code for _ in range(2)] == [200, 429]


def test_chat_falls_back_when_the_quota_ends(settings, app, monkeypatch):
    used = []

    def fake_answer(conn, profile, text, assistant, *rest):
        used.append(assistant)
        raise ValueError("deneme")

    monkeypatch.setattr(server, "CHATS_PER_DEVICE", 1)
    monkeypatch.setattr(server, "answer", fake_answer)
    helper = object()
    phone = _phone(create_app(settings, None, assistant=helper, public=True))
    pid = _profile(phone)
    for _ in range(2):
        phone.post("/meals/chat", json={"profile_id": pid, "text": MEAL})
    assert used == [helper, None]


def test_too_fast_phone_is_slowed_down(settings, app, monkeypatch):
    monkeypatch.setattr(server, "REQUESTS_PER_MINUTE", 2)
    limited = create_app(settings, None, public=True)
    fast, calm = _phone(limited), _phone(limited)
    assert [fast.get("/profiles").status_code for _ in range(3)] == [200, 200, 429]
    assert calm.get("/profiles").status_code == 200


def test_rate_limiter_window():
    now = [0.0]
    limiter = RateLimiter(1, 60, lambda: now[0])
    assert limiter.allow(1) and not limiter.allow(1)
    now[0] = 61
    assert limiter.allow(1)


def test_profiles_survive_a_restart(settings, app):
    phone = _phone(app)
    pid = _profile(phone)
    again = TestClient(create_app(settings, None, public=True), headers=dict(phone.headers))
    assert [p["id"] for p in again.get("/profiles").json()] == [pid]
