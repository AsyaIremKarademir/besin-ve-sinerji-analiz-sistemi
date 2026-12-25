from __future__ import annotations

import base64
import dataclasses
import json
import re
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from google import genai
from google.genai import types
from PIL import Image

from besin_sinerji.api.server import KEY_HEADER, create_app
from besin_sinerji.assistant.label_explainer import DAILY_REQUEST_LIMIT, LabelExplainer
from besin_sinerji.assistant.label_reader import LabelReader
from besin_sinerji.config import _DEFAULT_GEMINI_MODEL, load_settings
from besin_sinerji.data.condition_repository import label_tag_names
from besin_sinerji.data.db import connect, get_connection
from scripts.build_mobile_catalog import CATALOG_PATH
from tests.mobile_runner import phone

MODELS = _DEFAULT_GEMINI_MODEL.split(",")
LABEL = "pirinç, Zorbalin, kestirolat, tuz"
PROFILE = {
    "display_name": None,
    "age": 30,
    "sex": "female",
    "life_stage": "none",
    "height_cm": 165.0,
    "weight_kg": 60.0,
    "activity_level": "low_active",
    "diet_pattern": "omnivore",
    "goal": "general",
    "health_context": None,
    "conditions": ["celiac"],
    "allergies": [{"allergen": "milk", "kind": "allergy", "note": None}],
}


def _row(number, text="Kıvam verir.", tags=(), known=True):
    return {"no": number, "tanindi": known, "aciklama": text, "ozellikler": list(tags)}


def _answer(value, thought=False):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    parts = [{"text": "düşünce", "thought": True}] if thought else []
    parts += [{"text": text[:5]}, {"text": text[5:]}]
    return 200, {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}]}


def _error(code, reason="X"):
    return code, {"error": {"code": code, "message": "x", "status": "X", "details": [{"reason": reason}]}}


@pytest.fixture(scope="module")
def google():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.calls.append((self.path, self.headers["x-goog-api-key"], body))
            status, reply = self.server.replies.pop(0)
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.calls, server.replies = [], []
    server.url = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


@pytest.fixture(scope="module")
def computer(google, tmp_path_factory):
    folder = tmp_path_factory.mktemp("gemini")
    options = types.HttpOptions(base_url=google.url, timeout=20000, retry_options=types.HttpRetryOptions(attempts=1))
    client = genai.Client(api_key="deneme", http_options=options)
    settings = load_settings(env_file=folder / "olmayan.env")
    settings = dataclasses.replace(settings, db_path=folder / "deneme.db", gemini_api_key=None)
    with closing(connect(CATALOG_PATH)) as catalog:
        explainer = LabelExplainer(client, MODELS, label_tag_names(catalog))
    app = create_app(settings, "a", LabelReader(client, MODELS), explainer)
    computer = TestClient(app, headers={KEY_HEADER: "a"})
    computer.post("/profiles", json=PROFILE)
    computer.db_path = settings.db_path
    return computer


@pytest.fixture
def both(google, computer):
    with get_connection(computer.db_path) as conn:
        conn.execute("DELETE FROM LabelExplanation")
        conn.execute("DELETE FROM LabelRequestCount")
    output = BytesIO()
    Image.new("RGB", (800, 600), "white").save(output, "JPEG")
    photo = output.getvalue()
    gemini = {"key": "deneme", "baseUrl": google.url}

    def run(steps, replies):
        google.calls, google.replies = [], list(replies)
        expected = []
        for step in steps:
            if step == "read":
                response = computer.post("/label/read", files={"photo": ("a.jpg", photo, "image/jpeg")})
            else:
                response = computer.post("/label/explain", json={"profile_id": 1, "text": step})
            expected.append((response.status_code, response.json()))
        asked, left = google.calls, google.replies
        google.calls, google.replies = [], list(replies)
        calls = [["saveProfile", PROFILE]]
        encoded = base64.b64encode(photo).decode()
        calls += [["readLabel", encoded, gemini] if s == "read" else ["explainLabel", 1, s, gemini] for s in steps]
        actual = phone(calls)[1:]
        assert _bodies(google.calls) == _bodies(asked)
        assert len(google.replies) == len(left)
        return expected, actual

    return run


def _camel(value):
    if isinstance(value, dict):
        return {re.sub(r"_(\w)", lambda m: m[1].upper(), k): _camel(v) for k, v in value.items()}
    return [_camel(v) for v in value] if isinstance(value, list) else value


def _bodies(calls):
    found = []
    for path, key, body in calls:
        body = _camel(body)
        body["systemInstruction"].pop("role", None)
        for part in body["contents"][0]["parts"]:
            if "inlineData" in part:
                assert part["inlineData"].pop("data")
        found.append((path.split("/models/")[1], key, body))
    return found


def _same(expected, actual):
    for (status, body), found in zip(expected, actual, strict=True):
        assert found == ({"ok": body} if status == 200 else {"error": body["detail"], "status": status})


@pytest.mark.parametrize(
    "reply",
    [
        [_row(1, tags=["gluten", "uydurma"]), _row(2, known=False)],
        [_row(2, "Tatlandırır. Çölyak hastaları için güvenlidir."), _row(1, "Tamamen zararsızdır."), _row(1), _row(9)],
        [_row(1, "Uzun bir açıklama yazısı " * 20, ["milk", "gluten", "lactose"]), "x", {"no": "iki"}],
        [],
        "bozuk",
        "{}",
    ],
)
def test_explanations_match(both, reply):
    _same(*both([LABEL, LABEL, "pirinç, tuz"], [_answer(reply, thought=True), _answer([_row(1), _row(2)])]))


@pytest.mark.parametrize(
    "reply",
    [
        {"bulundu": True, "metin": " Şeker, süttozu (%12).\nFındık içerebilir. "},
        {"bulundu": True, "metin": "Şeker, [okunamadı], tuz"},
        {"bulundu": True, "metin": "a" * 3500},
        {"bulundu": True, "metin": "[okunamadı], [okunamadı]"},
        {"bulundu": False, "metin": "Şeker"},
        {"bulundu": True, "metin": 5},
        [],
        "bozuk",
    ],
)
def test_photo_text_matches(both, reply):
    _same(*both(["read"], [_answer(reply)]))


@pytest.mark.parametrize("code", [429, 500, 503, 504])
def test_busy_model_is_tried_once_more(both, google, code):
    _same(*both(["read"], [_error(code), _answer({"bulundu": True, "metin": "Şeker"})]))
    assert [path.split("/")[-1] for path, _, _ in google.calls] == [f"{m}:generateContent" for m in MODELS]


@pytest.mark.parametrize("replies", [[_error(503), _error(503), _error(503)], [_error(400), _error(400)]])
def test_failure_matches(both, replies):
    expected, actual = both(["read"], replies)
    assert [status for status, _ in expected] == [a["status"] for a in actual] == [503]


def test_rejected_key_is_explained(both, google):
    _, actual = both(["read"], [_error(400, "API_KEY_INVALID")] * 2)
    assert "anahtarını kabul etmedi" in actual[0]["error"]
    assert len(google.calls) == 1


def test_daily_limit_matches(both, google):
    reply = _answer({"bulundu": True, "metin": "Şeker"})
    expected, actual = both(["read"] * (DAILY_REQUEST_LIMIT + 1), [reply] * (DAILY_REQUEST_LIMIT + 1))
    _same(expected, actual)
    assert expected[-1][0] == 429
    assert len(google.calls) == DAILY_REQUEST_LIMIT
