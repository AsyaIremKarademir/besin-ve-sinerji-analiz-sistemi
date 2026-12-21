from __future__ import annotations

from datetime import date, datetime

import pytest

from besin_sinerji import service, weekly, weekly_pdf
from besin_sinerji.data import meal_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import UserProfile

PROFILE = UserProfile(age=30, sex="female", height_cm=165.0, weight_kg=60.0, activity_level="low_active", display_name="Ayşe")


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


@pytest.mark.parametrize(
    ("meal_time", "hour", "slot"),
    [
        ("breakfast", 20, "breakfast"),
        ("unknown", 8, "breakfast"),
        ("unknown", 13, "lunch"),
        ("unknown", 16, "snack"),
        ("unknown", 20, "dinner"),
        ("unknown", 2, "snack"),
    ],
)
def test_meal_slot(meal_time, hour, slot):
    assert weekly.meal_slot(meal_time, hour) == slot


def test_week_start_is_monday():
    assert weekly.week_start(date(2026, 12, 24)) == date(2026, 12, 21)
    assert weekly.week_start(date(2026, 12, 27)) == date(2026, 12, 21)


def test_week_report_groups_meals_and_sums_nutrients(conn):
    profile = service.save_profile(conn, PROFILE)
    lunch = service.analyze_meal(conn, "öğlen 1 kase mercimek çorbası ve 1 dilim beyaz ekmek", profile)
    breakfast = service.analyze_meal(conn, "sabah 1 haşlanmış yumurta", profile)
    monday = datetime(2026, 12, 21, 13, 0).astimezone()
    tuesday = datetime(2026, 12, 22, 8, 30).astimezone()
    meals = [
        weekly.from_analysis(lunch.analysis, "öğle", monday),
        weekly.from_analysis(breakfast.analysis, "kahvaltı", tuesday),
        weekly.from_analysis(breakfast.analysis, "geçen hafta", datetime(2026, 12, 14, 8, 0).astimezone()),
    ]
    report = weekly.week_report(conn, profile, date(2026, 12, 23), meals)

    assert report.start == date(2026, 12, 21)
    assert report.meal_count == 2
    assert report.logged_days == 2
    assert report.days[0].slots["lunch"][0].text == "öğle"
    assert report.days[1].slots["breakfast"][0].foods
    assert report.kcal_total == pytest.approx(report.days[0].kcal + report.days[1].kcal)
    protein = next(n for n in report.nutrients if n.code == "protein")
    assert protein.total > 0
    assert protein.daily_average == pytest.approx(protein.total / 2)
    assert not any(n.code in weekly.SKIPPED_NUTRIENTS for n in report.nutrients)


def test_saved_meals_are_listed_by_week(conn):
    profile = service.save_profile(conn, PROFILE)
    service.analyze_meal(conn, "akşam 1 porsiyon kuru fasulye", profile, save=True)
    today = date.today()
    meals = weekly.saved_meals(conn, profile.user_id, today, today)
    assert len(meals) == 1
    assert meals[0].slot == "dinner"
    assert meals[0].saved
    assert meals[0].kcal
    starts = meal_repository.week_starts(conn, profile.user_id)
    assert starts == [weekly.week_start(today).isoformat()]


def test_pdf_and_csv_export(conn):
    profile = service.save_profile(conn, PROFILE)
    lunch = service.analyze_meal(conn, "öğlen 1 kase mercimek çorbası", profile)
    meals = [weekly.from_analysis(lunch.analysis, "öğle <test>", datetime(2026, 12, 21, 13, 0).astimezone())]
    report = weekly.week_report(conn, profile, date(2026, 12, 21), meals)
    pdf = weekly_pdf.build_pdf(report, "Ayşe & Can", "Uyarı")
    assert pdf.startswith(b"%PDF")
    text = weekly_pdf.build_csv(report)
    assert "Öğle" in text
    assert "Pazartesi" in text
