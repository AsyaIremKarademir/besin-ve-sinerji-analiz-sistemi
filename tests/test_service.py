from __future__ import annotations

import json
from datetime import datetime

import pytest

from besin_sinerji import service, weekly
from besin_sinerji.data import meal_repository, profile_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.errors import NotFoundError
from besin_sinerji.data.models import Allergy, UserProfile

PROFILE = UserProfile(
    age=30,
    sex="female",
    height_cm=165.0,
    weight_kg=60.0,
    activity_level="low_active",
    display_name="Ayşe",
    allergies=(Allergy("milk"),),
)
MEAL = "öğlen 1 kase mercimek çorbası, 1 dilim beyaz ekmek ve 1 bardak çay"


@pytest.fixture(scope="module")
def seeded():
    connection = connect(MEMORY_DB)
    assert service.prepare_database(connection) is True
    yield connection
    connection.close()


@pytest.fixture
def conn(seeded):
    seeded.execute("SAVEPOINT test")
    yield seeded
    seeded.execute("ROLLBACK TO test")
    seeded.execute("RELEASE test")


def test_prepare_database_seeds_only_once(seeded):
    assert service.is_seeded(seeded)
    count = seeded.execute("SELECT COUNT(*) FROM Food").fetchone()[0]
    assert service.prepare_database(seeded) is False
    assert seeded.execute("SELECT COUNT(*) FROM Food").fetchone()[0] == count


def test_catalog_refresh_keeps_profile_and_meals():
    connection = connect(MEMORY_DB)
    service.prepare_database(connection)
    saved = service.save_profile(connection, PROFILE)
    service.analyze_meal(connection, MEAL, saved, save=True)
    before = service.history(connection, saved.user_id)
    connection.execute("DELETE FROM Food WHERE name = 'kuymak'")
    connection.execute("PRAGMA user_version = 0")

    assert service.prepare_database(connection) is True
    assert connection.execute("SELECT COUNT(*) FROM Food WHERE name = 'kuymak'").fetchone()[0] == 1
    assert service.history(connection, saved.user_id) == before
    assert service.prepare_database(connection) is False
    connection.close()


def test_is_seeded_false_without_schema():
    connection = connect(MEMORY_DB)
    assert service.is_seeded(connection) is False
    connection.close()


def test_save_profile_creates_and_updates(conn):
    created = service.save_profile(conn, PROFILE)
    assert created.user_id is not None
    assert created.allergens == {"milk"}

    changed = UserProfile(**{**PROFILE.__dict__, "weight_kg": 62.0, "allergies": (Allergy("egg", "intolerance"),)})
    updated = service.save_profile(conn, changed, created.user_id)
    assert updated.user_id == created.user_id
    assert updated.weight_kg == 62.0
    assert [(a.allergen, a.kind) for a in updated.allergies] == [("egg", "intolerance")]
    assert len(profile_repository.list_profiles(conn)) == 1


def test_analyze_without_consent_saves_nothing(conn):
    profile = service.save_profile(conn, PROFILE)
    result = service.analyze_meal(conn, MEAL, profile)
    assert not result.saved
    assert result.analysis.meal.items
    assert service.history(conn, profile.user_id) == []


def test_analyze_with_consent_saves_meal_and_snapshot(conn):
    profile = service.save_profile(conn, PROFILE)
    result = service.analyze_meal(conn, MEAL, profile, save=True)
    assert result.saved

    entries = service.history(conn, profile.user_id)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.meal.meal_id == result.meal_id
    assert entry.meal.meal_time == "lunch"
    assert len(entry.meal.items) == len(result.analysis.meal.items)
    assert entry.analysis.response_text == result.analysis.text
    assert entry.analysis.nutrient_summary["total_g"] == result.analysis.meal.total_g


def test_meal_saved_later_keeps_the_time_it_was_eaten(conn):
    profile = service.save_profile(conn, PROFILE)
    waiting = service.analyze_meal(conn, "1 kase mercimek çorbası", profile)
    eaten_at = datetime(2026, 12, 1, 12, 30).astimezone()
    service.store_analysis(conn, "1 kase mercimek çorbası", waiting.analysis, profile, True, eaten_at)
    meal = weekly.saved_meals(conn, profile.user_id, eaten_at.date(), eaten_at.date())[0]
    assert (meal.clock, meal.slot) == ("12:30", "lunch")


def test_unknown_portion_item_is_saved_without_amount(conn):
    profile = service.save_profile(conn, PROFILE)
    result = service.analyze_meal(conn, "akşam mercimek çorbası ve 1 dilim beyaz ekmek", profile, save=True)
    items = meal_repository.get_meal_items(conn, result.meal_id)
    unknown = [i for i in items if i.portion_status == "unknown"]
    assert unknown and all(i.amount_g is None for i in unknown)


def test_saving_requires_stored_profile(conn):
    with pytest.raises(ValueError):
        service.analyze_meal(conn, MEAL, PROFILE, save=True)


def test_invalid_text_raises_value_error(conn):
    with pytest.raises(ValueError):
        service.analyze_meal(conn, "   ", PROFILE)


def test_nutrient_rows_cover_all_nutrients(conn):
    result = service.analyze_meal(conn, MEAL, PROFILE)
    rows = service.nutrient_rows(result.analysis)
    assert len(rows) == len(result.analysis.comparison.nutrients)
    assert {"Besin ögesi", "Miktar", "Birim", "Günlük hedef", "Hedefe göre %", "Veri"} <= rows[0].keys()


def test_export_contains_profile_meals_and_analyses(conn):
    profile = service.save_profile(conn, PROFILE)
    service.analyze_meal(conn, MEAL, profile, save=True)
    service.analyze_meal(conn, "kahvaltıda 2 yumurta", profile, save=True)

    data = json.loads(service.export_json(conn, profile.user_id))
    assert data["profile"]["display_name"] == "Ayşe"
    assert data["profile"]["allergies"][0]["allergen"] == "milk"
    assert len(data["meals"]) == 2
    assert all(len(m["analyses"]) == 1 for m in data["meals"])
    assert "exported_at" in data and "app_version" in data


def test_delete_meal_checks_owner(conn):
    owner = service.save_profile(conn, PROFILE)
    other = service.save_profile(conn, PROFILE)
    meal_id = service.analyze_meal(conn, MEAL, owner, save=True).meal_id

    with pytest.raises(NotFoundError):
        service.delete_meal(conn, other.user_id, meal_id)
    service.delete_meal(conn, owner.user_id, meal_id)
    assert service.history(conn, owner.user_id) == []


def test_delete_history_keeps_profile(conn):
    profile = service.save_profile(conn, PROFILE)
    service.analyze_meal(conn, MEAL, profile, save=True)
    service.analyze_meal(conn, MEAL, profile, save=True)

    assert service.delete_history(conn, profile.user_id) == 2
    assert service.history(conn, profile.user_id) == []
    assert profile_repository.get_profile(conn, profile.user_id).user_id == profile.user_id


def test_delete_user_removes_everything(conn):
    profile = service.save_profile(conn, PROFILE)
    meal_id = service.analyze_meal(conn, MEAL, profile, save=True).meal_id

    service.delete_user(conn, profile.user_id)
    with pytest.raises(NotFoundError):
        profile_repository.get_profile(conn, profile.user_id)
    with pytest.raises(NotFoundError):
        meal_repository.get_meal(conn, meal_id)
    assert conn.execute("SELECT COUNT(*) FROM AnalysisResult WHERE meal_id = ?", (meal_id,)).fetchone()[0] == 0


def test_local_time_formats_utc_timestamp():
    text = service.local_time("2026-12-10 11:17:28")
    assert len(text) == 16 and text.startswith(("10.12.2026", "11.12.2026", "09.12.2026"))
