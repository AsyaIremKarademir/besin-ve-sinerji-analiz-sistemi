from __future__ import annotations

import dataclasses
import html
import random
import re
import shutil
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from besin_sinerji import weekly_pdf
from besin_sinerji.api.server import KEY_HEADER, create_app
from besin_sinerji.config import load_settings
from besin_sinerji.data.db import get_connection
from besin_sinerji.evaluation import load_cases
from besin_sinerji.weekly import week_start
from tests.mobile_runner import phone
from tests.test_mobile_day import MAN, PLAIN, PREGNANT, VEGAN, ready_db, tidy  # noqa: F401
from tests.test_mobile_meals import _difference as difference

NAMES = ("Ayşe & <Can>", None, "Deniz", None)
PROFILES = [{**p, "display_name": n} for p, n in zip((PLAIN, VEGAN, PREGNANT, MAN), NAMES, strict=True)]
MOVE_MEAL = "UPDATE Meal SET created_at = ? WHERE meal_id = ?"
CLOCK = re.compile(r";\d\d:\d\d;")


def _plain(markup):
    return html.unescape(re.sub("<[^>]+>", " ", markup.replace("<br/>", " "))).split()


def _page_text(page):
    return _plain(page.split("<body>")[1])


@pytest.fixture
def both(tmp_path, ready_db, monkeypatch):  # noqa: F811
    path = tmp_path / "deneme.db"
    shutil.copy(ready_db, path)
    settings = load_settings(env_file=tmp_path / "olmayan.env")
    app = create_app(dataclasses.replace(settings, db_path=path, gemini_api_key=None), "a")
    computer = TestClient(app, headers={KEY_HEADER: "a"})
    written = []

    class Recorded(weekly_pdf.Paragraph):
        def __init__(self, text, *args, **kwargs):
            written.append(text)
            super().__init__(text, *args, **kwargs)

    def pdf_text(url):
        written.clear()
        with monkeypatch.context() as patch:
            patch.setattr(weekly_pdf, "Paragraph", Recorded)
            response = computer.get(url)
        return response, _plain(" ".join(written))

    def run(meals, weeks):
        calls = [["saveProfile", p] for p in PROFILES]
        for profile in PROFILES:
            assert computer.post("/profiles", json=profile).status_code == 201
        meal_id = 0
        for profile, text, save, moment in meals:
            body = {"profile_id": profile, "text": text, "save": save}
            saved = computer.post("/meals/chat", json=body).json()["saved"]
            calls.append(["sendMeal", profile, text, save])
            if not saved:
                continue
            with get_connection(path) as conn:
                meal_id = conn.execute("SELECT MAX(meal_id) FROM Meal").fetchone()[0]
                conn.execute(MOVE_MEAL, (moment, meal_id))
            calls.append(["rows", MOVE_MEAL, [moment, meal_id]])
        first = len(calls)
        expected = []
        for profile, start in weeks:
            base, query = f"/profiles/{profile}/week", f"?start={start}" if start else ""
            expected.append(computer.get(base + query))
            expected.append(computer.get(f"{base}/csv{query}"))
            expected.append(pdf_text(f"{base}/pdf{query}"))
            calls += [[name, profile, start] for name in ("week", "weekCsv", "weekHtml")]
        actual = phone(calls)[first:]
        for number, call in enumerate(calls[first:]):
            got, want = actual[number], expected[number]
            response = want[0] if call[0] == "weekHtml" else want
            if response.status_code != 200:
                want = {"error": response.json()["detail"], "status": response.status_code}
            elif call[0] == "week":
                want = {"ok": response.json()}
            elif call[0] == "weekCsv":
                want = {"ok": CLOCK.sub(";saat;", response.content.decode())}
                got = {"ok": CLOCK.sub(";saat;", got["ok"])}
            else:
                want, got = {"ok": want[1]}, {"ok": _page_text(got["ok"])}
            got, want = tidy(got), tidy(want)
            assert got == want, (call, difference(want, got))
        return actual

    return run


@pytest.mark.parametrize("seed", range(4))
def test_weeks_match(both, seed):
    rng = random.Random(seed)
    texts = [case.text for case in load_cases()]
    now = datetime.now(timezone.utc)
    meals = []
    for _ in range(28):
        moment = now - timedelta(minutes=rng.randint(0, 24 * 60 * rng.choice([1, 7, 21])))
        text = rng.choice(texts) + rng.choice(["", ' "acı"; tuzsuz', "\nve 1 bardak ayran", " ve biraz süt"])
        meals.append((rng.randint(1, 4), text, rng.random() < 0.8, moment.strftime("%Y-%m-%d %H:%M:%S")))
    monday = week_start(date.today())
    starts = [None, *((monday - timedelta(days=7 * n)).isoformat() for n in range(4))]
    both(meals, [(profile, start) for profile in range(1, 5) for start in starts])


def test_week_borders_match(both):
    monday = datetime.combine(week_start(date.today()), datetime.min.time()).astimezone()
    moments = [monday, monday - timedelta(seconds=1), monday - timedelta(days=7), monday - timedelta(days=7, seconds=1)]
    meals = [
        (1, "2 yumurta", True, moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")) for moment in moments
    ]
    starts = [(monday.date() - timedelta(days=7 * n)).isoformat() for n in range(4)]
    results = both(meals, [(1, start) for start in starts])
    assert [r["ok"]["meal_count"] for r in results[:9:3]] == [1, 2, 1]


def test_empty_week_and_missing_profile_match(both):
    both([(1, "xyzzy", True, "2026-01-05 10:00:00")], [(1, None), (2, None), (9, None), (1, "2020-01-01")])


def test_wanted_week_is_checked():
    results = phone([["saveProfile", PLAIN], ["week", 1, "bozuk"], ["week", 1]])
    assert results[1] == results[2]
