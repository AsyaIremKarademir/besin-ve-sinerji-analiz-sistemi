from __future__ import annotations

import dataclasses

import pytest
from fastapi.testclient import TestClient

from besin_sinerji.api.access import KEY_LENGTH, key_matches, load_access_key
from besin_sinerji.api.server import KEY_HEADER, MAX_BODY_BYTES, create_app
from besin_sinerji.assistant.label_explainer import DAILY_REQUEST_LIMIT, LimitReachedError
from besin_sinerji.assistant.label_reader import PhotoError
from besin_sinerji.config import load_settings
from besin_sinerji.data.db import get_connection
from besin_sinerji.data.models import LabelExplanation
from besin_sinerji.data.profile_repository import get_profile
from besin_sinerji.rules.label import analyze_label

KEY = "deneme-anahtari"
LABEL = "Buğday unu, şeker, yağsız süttozu, tuz. Eser miktarda fındık içerebilir."
PROFILE = {
    "display_name": "Deneme",
    "age": 30,
    "sex": "female",
    "height_cm": 165,
    "weight_kg": 60,
    "activity_level": "low_active",
    "conditions": ["celiac"],
    "allergies": [{"allergen": "milk"}],
}


class FakeReader:
    def __init__(self, result="Şeker, tuz"):
        self.result = result
        self.photos = []

    def read(self, photo, reserve):
        self.photos.append(photo)
        if isinstance(self.result, Exception):
            raise self.result
        assert reserve()
        return self.result


class FakeExplainer:
    def __init__(self):
        self.asked = []

    def explain(self, terms, reserve):
        self.asked.append(list(terms))
        assert reserve()
        return [LabelExplanation(t, True, "Deneme açıklaması.", (), "deneme") for t in terms]


@pytest.fixture(scope="module")
def settings(tmp_path_factory):
    folder = tmp_path_factory.mktemp("api")
    base = load_settings(env_file=folder / "olmayan.env")
    return dataclasses.replace(base, db_path=folder / "deneme.db", gemini_api_key=None)


def _client(settings, reader=None, explainer=None, key=KEY):
    headers = {KEY_HEADER: key} if key else {}
    return TestClient(create_app(settings, KEY, reader, explainer), headers=headers)


@pytest.fixture
def client(settings):
    return _client(settings)


@pytest.fixture
def profile_id(client):
    return client.post("/profiles", json=PROFILE).json()["profile"]["id"]


@pytest.mark.parametrize("key", [None, "yanlis", ""])
@pytest.mark.parametrize("path", ["/status", "/profiles", "/options", "/docs", "/openapi.json", "/yok"])
def test_nothing_opens_without_the_key(settings, key, path):
    assert _client(settings, key=key).get(path).status_code == 401


def test_app_needs_a_key(settings):
    with pytest.raises(ValueError):
        create_app(settings, "")


def test_access_key_is_created_once(tmp_path):
    path = tmp_path / "alt" / "api_key.txt"
    key = load_access_key(path)
    assert len(key) == KEY_LENGTH
    assert load_access_key(path) == key
    assert load_access_key(tmp_path / "baska.txt") != key


def test_key_comparison():
    assert key_matches("abc", " abc ")
    assert not key_matches("abc", "şey")
    assert not key_matches("abc", None)


def test_status_without_gemini(client):
    body = client.get("/status").json()
    assert body["ok"] is True
    assert body["ai_available"] is False
    assert body["daily_limit"] == DAILY_REQUEST_LIMIT


def test_options_have_names(client):
    body = client.get("/options").json()
    codes = {c["code"] for c in body["conditions"]}
    assert "celiac" in codes and "pregnancy" not in codes
    assert all(a["name"] for a in body["allergens"])
    assert body["ranges"]["age"] == [18, 120]


def test_profile_is_created_listed_and_updated(client, profile_id):
    stored = next(p for p in client.get("/profiles").json() if p["id"] == profile_id)
    assert stored["conditions"] == ["celiac"]
    assert stored["allergies"] == [{"allergen": "milk", "kind": "allergy", "note": None}]
    changed = client.put(f"/profiles/{profile_id}", json={**PROFILE, "conditions": [], "allergies": []})
    assert changed.status_code == 200
    assert changed.json()["profile"]["conditions"] == []


@pytest.mark.parametrize(
    "change",
    [{"age": 5}, {"conditions": ["uydurma"]}, {"allergies": [{"allergen": "uydurma"}]}, {"sex": "x"}, {"fazla": 1}],
)
def test_wrong_profile_is_refused(client, change):
    before = len(client.get("/profiles").json())
    answer = client.post("/profiles", json={**PROFILE, **change})
    assert answer.status_code == 422
    assert isinstance(answer.json()["detail"], str)
    assert len(client.get("/profiles").json()) == before


def test_missing_profile(client):
    assert client.put("/profiles/999999", json=PROFILE).status_code == 404
    assert client.post("/label/check", json={"profile_id": 999999, "text": LABEL}).status_code == 404


def test_label_result_matches_the_engine(client, settings, profile_id):
    body = client.post("/label/check", json={"profile_id": profile_id, "text": LABEL}).json()
    with get_connection(settings.db_path) as conn:
        expected = analyze_label(conn, LABEL, get_profile(conn, profile_id))
    assert body["verdict"] == expected.verdict == "unsuitable"
    assert [f["status"] for f in body["findings"]] == [f.status for f in expected.findings]
    assert len(body["warnings"]) == len(expected.warnings)
    assert {s["id"] for s in body["sources"]} == set(expected.source_ids)
    assert body["personalized"] is True
    assert "kesin güvenli" in body["safety_note"]


def test_label_text_limits(client, profile_id):
    assert client.post("/label/check", json={"profile_id": profile_id, "text": "  "}).status_code == 422
    assert client.post("/label/check", json={"profile_id": profile_id, "text": "a" * 3001}).status_code == 422


def test_photo_is_read(settings):
    reader = FakeReader("Şeker, [okunamadı], tuz")
    client = _client(settings, reader)
    before = client.get("/status").json()["requests_left"]
    body = client.post("/label/read", files={"photo": ("e.jpg", b"foto", "image/jpeg")}).json()
    assert body == {"text": "Şeker, [okunamadı], tuz", "has_unreadable": True, "requests_left": before - 1}
    assert reader.photos == [b"foto"]


@pytest.mark.parametrize("error, status", [(PhotoError("Foto kötü"), 422), (LimitReachedError("Hak bitti"), 429)])
def test_photo_errors_are_explained(settings, error, status):
    answer = _client(settings, FakeReader(error)).post("/label/read", files={"photo": ("e.jpg", b"x", "image/jpeg")})
    assert answer.status_code == status
    assert answer.json()["detail"] == str(error)


def test_photo_without_gemini(client):
    assert client.post("/label/read", files={"photo": ("e.jpg", b"x", "image/jpeg")}).status_code == 503


def test_too_large_upload_is_refused_before_reading(settings):
    reader = FakeReader()
    headers = {"content-length": str(MAX_BODY_BYTES + 1)}
    assert _client(settings, reader).post("/label/read", content=b"x", headers=headers).status_code == 413
    assert reader.photos == []


def test_unknown_ingredient_is_explained_once(settings):
    explainer = FakeExplainer()
    client = _client(settings, explainer=explainer)
    data = {"profile_id": client.post("/profiles", json=PROFILE).json()["profile"]["id"], "text": "Şeker, zırtapozin"}
    assert client.post("/label/check", json=data).json()["unasked"]
    assert explainer.asked == []
    body = client.post("/label/explain", json=data).json()
    assert body["unasked"] == []
    assert [f["explained_by_ai"] for f in body["findings"]] == [False, True]
    client.post("/label/explain", json=data)
    assert len(explainer.asked) == 1



def test_real_server_answers_parallel_requests(settings, profile_id):
    import socket
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    import httpx
    import uvicorn

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(settings, KEY), host="127.0.0.1", port=port, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.05)
        calls = [("/profiles", None), ("/options", None), ("/label/check", {"profile_id": profile_id, "text": LABEL})] * 8
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={KEY_HEADER: KEY}) as http:
            def send(call):
                path, body = call
                return (http.post(path, json=body) if body else http.get(path)).status_code

            with ThreadPoolExecutor(8) as pool:
                codes = list(pool.map(send, calls))
    finally:
        server.should_exit = True
        thread.join(10)
    assert codes == [200] * len(calls)
