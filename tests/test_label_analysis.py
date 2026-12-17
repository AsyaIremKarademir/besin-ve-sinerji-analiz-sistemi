from __future__ import annotations

import pytest

from besin_sinerji.data import label_repository
from besin_sinerji.data.db import MEMORY_DB, connect
from besin_sinerji.data.models import Allergy, UserProfile
from besin_sinerji.data.schema import create_schema
from besin_sinerji.data.seed import seed_all, seed_label_ingredients
from besin_sinerji.rules.label import analyze_label
from besin_sinerji.text.label import ALLERGEN_TAGS, CONTAINS, MAY_CONTAIN, LabelMatcher, parse_label

BISCUIT = """İçindekiler: Buğday unu, şeker, bitkisel yağ (palm, ayçiçek), yağsız süt tozu (%5,5),
emülgatör (soya lesitini, E471), kabartıcı (sodyum bikarbonat), tuz, asitlik düzenleyici: sitrik asit.
Eser miktarda fındık ve yer fıstığı içerebilir.
Besin Değerleri 100 g: Enerji 500 kcal, Yağ 20 g
Alerjen uyarısı: gluten, süt ve soya içerir."""


@pytest.fixture(scope="module")
def conn():
    connection = connect(MEMORY_DB)
    create_schema(connection)
    seed_all(connection)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def ingredients(conn):
    return label_repository.list_label_ingredients(conn)


@pytest.fixture(scope="module")
def matcher(conn, ingredients):
    return LabelMatcher(ingredients, label_repository.list_label_functions(conn))


def _profile(*conditions, **changes):
    fields = {"age": 35, "sex": "female", "height_cm": 165.0, "weight_kg": 65.0, "activity_level": "active"}
    return UserProfile(**{**fields, "conditions": conditions, **changes})


def _tags(matcher, text):
    tags = {}
    for entry in parse_label(text, matcher):
        for tag, certainty in entry.tags.items():
            if certainty == CONTAINS or tag not in tags:
                tags[tag] = certainty
    return tags


def _names(matcher, text, kind="ingredient"):
    return [e.name for e in parse_label(text, matcher) if e.kind == kind]


def test_seed_is_repeatable(conn, ingredients):
    assert seed_label_ingredients(conn) == len(ingredients)
    assert label_repository.list_label_ingredients(conn) == ingredients


def test_full_label_is_parsed(matcher):
    entries = parse_label(BISCUIT, matcher)
    by_name = {(e.name, e.trace, e.declared): e for e in entries}

    assert {e.kind for e in entries} == {"ingredient"}
    assert by_name["soya lesitini", False, False].role == "emülgatör"
    assert by_name["Sitrik asit", False, False].role == "asitlik düzenleyici"
    assert by_name["fındık", True, False].tags == {"tree_nut": MAY_CONTAIN}
    assert by_name["yer fıstığı", True, False].tags == {"peanut": MAY_CONTAIN}
    assert by_name["süt", False, True].tags == {"milk": CONTAINS, "lactose": CONTAINS}
    assert ("palm yağı", False, False) in by_name
    assert not any("Enerji" in e.text for e in entries)


@pytest.mark.parametrize(
    "template",
    [
        "su, {}, tuz",
        "İçindekiler: Su (%40), {} (%2,5), tuz.",
        "emülgatör ({}), su",
        "Koruyucu: {}; su",
        "su; tuz; {}. Eser miktarda susam içerebilir.",
        "su, tuz, {}\nFındık içerebilir",
        "su, tuz, {}. Hardal içermez.",
    ],
)
def test_no_allergen_is_missed(matcher, ingredients, template):
    missed = []
    for item in ingredients:
        expected = {t for t in item.tags if t in ALLERGEN_TAGS}
        for term in (item.name, *item.aliases, *([item.e_code] if item.e_code else [])):
            for form in (term, term.replace("i", "İ").upper(), term.upper()):
                tags = _tags(matcher, template.format(form))
                if any(tags.get(t) != CONTAINS for t in expected):
                    missed.append((form, expected, tags))

    assert missed == []


@pytest.mark.parametrize(
    ("text", "tag", "certainty"),
    [
        ("fındıklı çikolata", "tree_nut", CONTAINS),
        ("yer fıstıklı bar", "peanut", CONTAINS),
        ("antep fıstıklı ezme", "tree_nut", CONTAINS),
        ("buğday unundan yapılan galeta", "gluten", CONTAINS),
        ("sütlü kakaolu fındık kreması", "milk", CONTAINS),
        ("yumurtalar", "egg", CONTAINS),
        ("fıstık", "peanut", MAY_CONTAIN),
        ("kılıç balığı", "fish", MAY_CONTAIN),
        ("kars peyniri", "milk", MAY_CONTAIN),
        ("lesitin", "soy", MAY_CONTAIN),
        ("E160b, E472", "milk", None),
        ("laktozsuz süt", "lactose", MAY_CONTAIN),
        ("laktozsuz süt", "milk", CONTAINS),
        ("glutensiz yulaf", "gluten", MAY_CONTAIN),
        ("karabuğday unu", "gluten", None),
        ("hindistan cevizi unu", "gluten", None),
        ("hindistan cevizi", "tree_nut", None),
        ("pirinç sütü", "milk", None),
        ("un işlem maddesi (E300)", "gluten", None),
        ("maltitol şurubu", "gluten", None),
        ("glutensiz", "gluten", None),
        ("su. Gluten içermez.", "gluten", None),
        ("su. Süt, yumurta ve soya içermez.", "egg", None),
    ],
)
def test_tricky_names(matcher, text, tag, certainty):
    assert _tags(matcher, text).get(tag) == certainty


@pytest.mark.parametrize(
    ("text", "tag", "certainty"),
    [
        ("modifiye nişasta", "gluten", MAY_CONTAIN),
        ("modifiye nişasta (mısır)", "gluten", None),
        ("nişasta (buğday)", "gluten", CONTAINS),
        ("modifiye nişasta (E1422)", "gluten", MAY_CONTAIN),
        ("modifiye nişasta (kıvam arttırıcı)", "gluten", MAY_CONTAIN),
        ("modifiye nişasta (xyz)", "gluten", MAY_CONTAIN),
        ("lesitin (ayçiçek)", "soy", None),
        ("lesitin (soya)", "soy", CONTAINS),
        ("glukoz şurubu (buğday)", "gluten", None),
        ("un (buğday)", "gluten", CONTAINS),
    ],
)
def test_origin_in_parentheses_settles_uncertainty(matcher, text, tag, certainty):
    assert _tags(matcher, text).get(tag) == certainty


@pytest.mark.parametrize(
    "text",
    [
        "Buğday unu, süt tozu, fındık içerebilir",
        "Buğday unu, süt tozu\nFındık işlenen tesiste üretilmiştir",
        "Buğday unu, süt tozu (fındık içerebilir), tuz",
        "Buğday unu, süt tozu. Fındık içeren ürünlerle aynı hatta üretilmiştir.",
        "Buğday unu, süt tozu. Aynı hatta fındık işlenmektedir.",
        "Buğday unu, süt tozu. Fındık eser miktarda bulunabilir.",
        "Buğday unu, süt tozu Eser miktarda fındık içerebilir",
        "Eser miktarda fındık içerebilir. İçindekiler: Buğday unu, süt tozu",
    ],
)
def test_trace_warning_does_not_soften_ingredients(matcher, text):
    tags = _tags(matcher, text)

    assert tags["gluten"] == tags["milk"] == CONTAINS
    assert tags["tree_nut"] == MAY_CONTAIN


def test_codes_lines_and_hyphens(matcher):
    assert _names(matcher, "E-330, e 160a, E471,322") == [
        "Sitrik asit",
        "Karotenler",
        "Yağ asitlerinin mono- ve digliseritleri",
        "Lesitinler",
    ]
    assert _names(matcher, "Buğday unu\nŞeker\nTuz") == ["buğday unu", "şeker", "tuz"]
    assert _names(matcher, "yağsız süt to-\nzu, buğday\nunu") == ["yağsız süt tozu", "buğday unu"]


def test_role_after_the_ingredient_is_not_a_separate_entry(matcher):
    entries = parse_label("sülfür dioksit (koruyucu), bitkisel yağ (kanola değişen oranlarda), baharatlar (kimyon)", matcher)

    assert [(e.name, e.kind) for e in entries] == [
        ("Kükürt dioksit", "ingredient"),
        ("bitkisel yağ", "ingredient"),
        ("kanola yağı", "ingredient"),
        ("kimyon", "ingredient"),
    ]


def test_unknown_ingredient_is_reported_not_guessed(matcher):
    entries = parse_label("pirinç, zorbalin, E777, buğdyy, koruyucu", matcher)
    unknown = {e.name: e for e in entries if e.kind == "unknown"}

    assert list(unknown) == ["zorbalin", "E777", "buğdyy"]
    assert unknown["buğdyy"].suggestion == "buğday"
    assert unknown["zorbalin"].suggestion is None
    assert [e.name for e in entries if e.kind == "class"] == ["koruyucu"]


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("pirinç, arpa maltı özütü", "unsuitable"),
        ("pirinç, nişasta", "caution"),
        ("pirinç. Eser miktarda gluten içerebilir.", "caution"),
        ("pirinç, zorbalin", "unknown"),
        ("pirinç, koruyucu", "unspecified"),
        ("pirinç, tuz", "ok"),
        ("asdf qwer", "unreadable"),
        ("", "unreadable"),
        ("12 34, %5", "unreadable"),
    ],
)
def test_verdict_for_celiac(conn, text, verdict):
    result = analyze_label(conn, text, _profile("celiac"))

    assert result.verdict == verdict
    assert result.is_complete == (verdict in ("unsuitable", "caution", "ok"))


def test_unknown_stays_visible_next_to_a_warning(conn):
    result = analyze_label(conn, "buğday unu, zorbalin", _profile("celiac"))

    assert result.verdict == "unsuitable"
    assert not result.is_complete
    assert [f.entry.name for f in result.unknown] == ["zorbalin"]


def test_every_condition_rule_can_fire(conn):
    from besin_sinerji.data import condition_repository

    terms = {t: i.name for i in label_repository.list_label_ingredients(conn) for t in i.tags}
    for condition in condition_repository.list_conditions(conn):
        changes = {"life_stage": "pregnant"} if condition.code == "pregnancy" else {}
        profile = _profile(*(() if changes else (condition.code,)), **changes)
        for rule in condition.rules:
            if rule.target_type != "tag":
                continue
            for target in rule.targets:
                result = analyze_label(conn, terms[target], profile)
                found = [w for w in (*result.warnings, *result.favors) if rule.message in w.message]
                assert found and found[0].source_ids == (rule.source_id,), (rule.rule_id, target)


def test_no_condition_means_no_warning(conn):
    result = analyze_label(conn, BISCUIT, _profile())

    assert result.verdict == "ok"
    assert result.warnings == ()


def test_warnings_group_ingredients_and_put_serious_first(conn):
    profile = _profile("diabetes", allergies=(Allergy("milk"), Allergy("peanut")))
    result = analyze_label(conn, BISCUIT + " Glukoz şurubu içerir.", profile)

    assert [w.severity for w in result.warnings] == sorted(
        (w.severity for w in result.warnings), key=["high", "medium", "low"].index
    )
    milk = next(w for w in result.warnings if w.code == "milk")
    assert milk.severity == "high" and {"yağsız süt tozu", "süt"} <= set(milk.foods) and milk.source_ids
    assert next(w for w in result.warnings if w.code == "peanut").severity == "medium"


def test_mollusc_is_a_soft_warning_for_shellfish_allergy(conn):
    result = analyze_label(conn, "midye", _profile(allergies=(Allergy("shellfish"),)))

    assert result.verdict == "caution"


def test_nutrient_rules_are_listed_as_unchecked(conn):
    result = analyze_label(conn, "pirinç, tuz", _profile("hypertension"))

    assert result.unchecked_nutrients == ("tuz",)
    assert result.verdict == "caution"


@pytest.mark.parametrize(
    ("diet", "text", "verdict"),
    [
        ("vegan", "süt", "caution"),
        ("vegan", "bal", "caution"),
        ("vegan", "E471", "caution"),
        ("vegetarian", "jelatin", "caution"),
        ("vegetarian", "süt", "ok"),
        ("vegetarian", "karides", "caution"),
        ("pescatarian", "karides", "ok"),
        ("pescatarian", "tavuk eti", "caution"),
        ("omnivore", "jelatin", "ok"),
    ],
)
def test_diet_pattern(conn, diet, text, verdict):
    assert analyze_label(conn, text, _profile(diet_pattern=diet)).verdict == verdict


def test_descriptions_explain_the_ingredient(conn):
    result = analyze_label(conn, "tatlandırıcı (E951), malt özütü, karabuğday, titanyum dioksit", _profile())
    text = {f.entry.name: f.description for f in result.findings}

    assert "E951" in text["Aspartam"] and "tatlandırıcı" in text["Aspartam"]
    assert "Gluten" in text["malt özütü"]
    assert "gluten içermez" in text["karabuğday"]
    assert "izinli görünmüyor" in text["Titanyum dioksit"]


def test_function_names_are_explained(conn):
    for function in label_repository.list_label_functions(conn):
        for term in (function.name, *function.aliases, function.name + "ler"):
            finding = analyze_label(conn, term, _profile()).findings[0]
            assert finding.status == "unspecified", term
            assert finding.description.startswith(function.description), term


def test_additive_says_what_it_does(conn):
    result = analyze_label(conn, "emülgatör (E471), sodyum bikarbonat, E330", _profile())
    text = [f.description for f in result.findings]

    assert "görevi emülgatör" in text[0] and "yağ ile suyun" in text[0]
    assert "görevi kabartıcı" in text[1]
    assert "asit" in text[2]


def test_every_ingredient_has_an_explanation(ingredients):
    assert [i.name for i in ingredients if not i.description and not i.functions] == []


def test_misspelled_filler_word_is_ignored(matcher):
    assert _names(matcher, "elma konsantrosü", "unknown") == []
    assert _names(matcher, "elma konsantrosü") == ["elma"]


@pytest.mark.parametrize(
    "text",
    [
        "pamuk yağı, ay çekirdeği, vanilya özütü, köri, muskat, dereotu, yoğurt kültürü, starter kültürler",
        "D3 vitamini, B12 vitamini, folik asit, niasin, çinko, potasyum iyodat, taurin, kolajen",
        "sebze, kuru meyve, vişne suyu, keçiboynuzu unu, limon kabuğu, karnıyarık otu",
        "et suyu, bulyon, ketçap, reçel, lokum, mısır gevreği, müsli, pandispanya",
        "labne, mozzarella, ekşi krema, peynir altı suyu permeatı, kahve kreması, damla çikolata",
        "tütsü aroması, doğal çilek aroması, karamel rengi, fosfatlar, nitrit, sodyum karbonat",
    ],
)
def test_common_label_words_are_known(matcher, text):
    assert _names(matcher, text, "unknown") == []


def test_spelta_is_not_suitable_for_celiac(conn):
    assert analyze_label(conn, "pirinç unu, spelta", _profile("celiac")).verdict == "unsuitable"


@pytest.mark.parametrize(
    ("text", "tag", "certainty"),
    [
        ("şeker, yağsız süttozu", "milk", "contains"),
        ("şeker, tam yağlı süttozu", "lactose", "contains"),
        ("orkinos, ayçiçek yağı, tuz", "fish", "contains"),
        ("su, süt bileşenleri, tuz", "milk", "contains"),
        ("şeker, gofret yaprağı", "gluten", "contains"),
        ("su, peyniraltı suyu proteini konsantresi", "lactose", "contains"),
        ("maltodekstrin, omega-3 yağ asitleri", "fish", "may_contain"),
        ("şeker, laktoz monohidrat", "lactose", "contains"),
    ],
)
def test_real_label_spellings_keep_their_allergens(matcher, text, tag, certainty):
    assert {t: c for e in parse_label(text, matcher) for t, c in e.tags.items()}.get(tag) == certainty


@pytest.mark.parametrize(
    "text",
    [
        "Su, şeker (S) veya fruktoz-glukoz şurubu (F), karbondioksit, kafein (maks. 0,150 g/l)",
        "emülgatörler (yağ asitlerinin mono ve digliseridleri, poligliserol polirisinolat, amonyum fosfatidler)",
        "gofret yaprağı, shea, sade yağ, marshmallow, kakao kuru maddesi en az %30'dur",
        "vitaminler (A, E, C, D3, B1, B2, B6, B12, pteroilmonoglutamik asit, kalsiyum D-pantotenat)",
        "mürver, aspir çiçeği konsantresi, frenk üzümü, misket limonu, turna yemişi, gam arabik, keçi boynuzu gamı",
        "kakao yağı. Serin ve kuru yerde muhafaza ediniz",
        "su, tuz. Üretim tarihi, tavsiye edilen tüketim tarihi ve parti no kapak üzerindedir",
    ],
)
def test_real_label_wording_is_understood(matcher, text):
    assert _names(matcher, text, "unknown") == []


def test_nutrition_table_is_not_read_as_ingredients(matcher):
    entries = parse_label("İçindekiler: pirinç, tuz. Enerji (kJ/kcal) 1500/360 Yağ (g) 2 Protein (g) 7", matcher)
    assert [e.name for e in entries] == ["pirinç", "tuz"]


def test_unknown_code_is_still_reported(matcher):
    assert "E777" in _names(matcher, "su, E777", "unknown")


def test_unreadable_part_never_looks_fine(conn):
    for text in ("pirinç, [okunamadı], tuz", "pirinç, tuz [okunamadı]", "pirinç [okunamadı] tuz", "pirinç, tuz, [okunamadı]"):
        assert analyze_label(conn, text, _profile()).verdict == "unknown", text
