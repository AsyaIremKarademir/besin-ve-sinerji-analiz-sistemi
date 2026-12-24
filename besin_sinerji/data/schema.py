from __future__ import annotations

import sqlite3

FOOD_CATEGORIES = (
    "baklagil",
    "tahil",
    "sebze",
    "meyve",
    "sut_urunu",
    "et_balik_yumurta",
    "kuruyemis_tohum",
    "yag",
    "icecek",
    "baharat",
    "tatli",
    "yemek",
    "diger",
)

NUTRIENT_UNITS = ("kcal", "g", "mg", "µg")
NUTRIENT_CATEGORIES = ("enerji", "makro", "vitamin", "mineral", "diger")
VALUE_STATUSES = ("measured", "estimated", "missing")

SEXES = ("female", "male")
LIFE_STAGES = ("none", "pregnant", "lactating")
ACTIVITY_LEVELS = ("sedentary", "low_active", "active", "very_active")
DIET_PATTERNS = ("omnivore", "vegetarian", "vegan", "pescatarian")
GOALS = ("general", "maintain", "lose", "gain")
ALLERGY_KINDS = ("allergy", "intolerance")
ALLERGENS = (
    "gluten",
    "milk",
    "lactose",
    "egg",
    "peanut",
    "tree_nut",
    "soy",
    "fish",
    "shellfish",
    "sesame",
    "mustard",
    "celery",
    "sulfite",
)

AGE_RANGE = (18, 120)
HEIGHT_CM_RANGE = (100.0, 250.0)
WEIGHT_KG_RANGE = (30.0, 300.0)
HEALTH_CONTEXT_MAX_LENGTH = 200

MEAL_TIMES = ("breakfast", "lunch", "dinner", "snack", "unknown")
PORTION_STATUSES = ("given", "estimated", "unknown")
MEAL_TEXT_MAX_LENGTH = 1000

SOURCE_TYPES = ("fact_sheet", "journal_article", "database", "guideline", "product")
RULE_DIRECTIONS = ("supportive", "reducing", "conditional", "context", "caution")
RULE_SCOPES = ("meal", "diet", "supplement")
EVIDENCE_LEVELS = ("well_supported", "conditional", "limited")
RULE_STATUSES = ("review", "active", "retired")

REFERENCE_TYPES = ("RDA", "AI", "UL", "CDRR", "RDA_PER_KG", "AMDR_MIN", "AMDR_MAX")
REFERENCE_UNITS = NUTRIENT_UNITS + ("g/kg", "%E")
REFERENCE_SCOPES = ("total_intake", "supplement_only", "preformed_only")

FOOD_TAGS = ("nonheme_iron", "heme_iron", "polyphenol", "phytate", "oxalate", "curcumin", "piperine")
ALLERGEN_CERTAINTIES = ("contains", "may_contain")

LABEL_TAG_KINDS = ("allergen", "possible", "component")
CONDITION_KINDS = ("disease", "medication", "life_stage")
CONDITION_TARGET_TYPES = ("tag", "nutrient")
CONDITION_LEVELS = ("avoid", "limit", "caution", "info", "favor")
DIET_SUITABILITY = ("yes", "maybe", "no")


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


FOOD_TABLES = f"""
CREATE TABLE IF NOT EXISTS Food (
    food_id         INTEGER PRIMARY KEY,
    name            TEXT    NOT NULL UNIQUE,
    category        TEXT    NOT NULL CHECK (category IN ({_sql_list(FOOD_CATEGORIES)})),
    source          TEXT    NOT NULL,           -- örn. 'USDA FoodData Central'
    source_ref      TEXT,                       -- kaynaktaki kimlik, örn. FDC ID
    source_version  TEXT,                       -- kaynak sürümü / erişim tarihi
    note            TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS Nutrient (
    nutrient_id     INTEGER PRIMARY KEY,
    code            TEXT    NOT NULL UNIQUE,    -- koddaki sabit ad, örn. 'iron'
    name            TEXT    NOT NULL,           -- Türkçe görünen ad, örn. 'Demir'
    unit            TEXT    NOT NULL CHECK (unit IN ({_sql_list(NUTRIENT_UNITS)})),
    category        TEXT    NOT NULL CHECK (category IN ({_sql_list(NUTRIENT_CATEGORIES)}))
) STRICT;

CREATE TABLE IF NOT EXISTS FoodNutrient (
    food_id         INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    nutrient_id     INTEGER NOT NULL REFERENCES Nutrient(nutrient_id) ON DELETE RESTRICT,
    amount_per_100g REAL    CHECK (amount_per_100g IS NULL OR amount_per_100g >= 0),
    status          TEXT    NOT NULL DEFAULT 'measured'
                            CHECK (status IN ({_sql_list(VALUE_STATUSES)})),
    source_note     TEXT,
    PRIMARY KEY (food_id, nutrient_id),
    -- Eksik değer yalnızca NULL ile, NULL yalnızca eksik değerle gösterilir.
    CHECK ((status = 'missing') = (amount_per_100g IS NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS FoodAlias (
    alias_id        INTEGER PRIMARY KEY,
    food_id         INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    alias           TEXT    NOT NULL CHECK (length(trim(alias)) > 0),
    -- Aynı ad farklı gıdalara ait olabilir (örn. 'peynir'); bu belirsizlik
    -- eşleştirme modülünde kullanıcıya sorulur. Aynı gıdada tekrar edemez.
    UNIQUE (food_id, alias)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_food_alias_alias ON FoodAlias(alias);
CREATE INDEX IF NOT EXISTS idx_food_nutrient_nutrient ON FoodNutrient(nutrient_id);
"""

PROFILE_TABLES = f"""
CREATE TABLE IF NOT EXISTS UserProfile (
    user_id         INTEGER PRIMARY KEY,
    display_name    TEXT    CHECK (display_name IS NULL OR length(display_name) <= 50),
    age             INTEGER NOT NULL CHECK (age BETWEEN {AGE_RANGE[0]} AND {AGE_RANGE[1]}),
    sex             TEXT    NOT NULL CHECK (sex IN ({_sql_list(SEXES)})),
    life_stage      TEXT    NOT NULL DEFAULT 'none'
                            CHECK (life_stage IN ({_sql_list(LIFE_STAGES)})),
    height_cm       REAL    NOT NULL
                            CHECK (height_cm BETWEEN {HEIGHT_CM_RANGE[0]} AND {HEIGHT_CM_RANGE[1]}),
    weight_kg       REAL    NOT NULL
                            CHECK (weight_kg BETWEEN {WEIGHT_KG_RANGE[0]} AND {WEIGHT_KG_RANGE[1]}),
    activity_level  TEXT    NOT NULL CHECK (activity_level IN ({_sql_list(ACTIVITY_LEVELS)})),
    diet_pattern    TEXT    NOT NULL DEFAULT 'omnivore'
                            CHECK (diet_pattern IN ({_sql_list(DIET_PATTERNS)})),
    goal            TEXT    NOT NULL DEFAULT 'general' CHECK (goal IN ({_sql_list(GOALS)})),
    -- Kullanıcının isteğe bağlı olarak paylaştığı kısa sağlık bağlamı. Teşhis için
    -- kullanılmaz; yalnızca yanıt dilinde temkin ve profesyonel yönlendirme sağlar (NFR-2).
    health_context  TEXT    CHECK (health_context IS NULL
                                   OR length(health_context) <= {HEALTH_CONTEXT_MAX_LENGTH}),
    created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- Gebelik ve emzirme yalnızca kadın profilinde seçilebilir.
    CHECK (life_stage = 'none' OR sex = 'female')
) STRICT;

CREATE TABLE IF NOT EXISTS UserAllergy (
    user_id         INTEGER NOT NULL REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    allergen        TEXT    NOT NULL CHECK (allergen IN ({_sql_list(ALLERGENS)})),
    kind            TEXT    NOT NULL DEFAULT 'allergy'
                            CHECK (kind IN ({_sql_list(ALLERGY_KINDS)})),
    note            TEXT    CHECK (note IS NULL OR length(note) <= 100),
    PRIMARY KEY (user_id, allergen)
) STRICT;

CREATE TRIGGER IF NOT EXISTS trg_user_profile_updated_at
AFTER UPDATE ON UserProfile
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE UserProfile SET updated_at = CURRENT_TIMESTAMP WHERE user_id = NEW.user_id;
END;
"""

MEAL_TABLES = f"""
CREATE TABLE IF NOT EXISTS Meal (
    meal_id         INTEGER PRIMARY KEY,
    -- Profil isteğe bağlıdır (rapor 6.1, adım 1). Profil silinince öğün geçmişi de
    -- silinir; sağlıkla ilişkili veriler sahipsiz biçimde saklanmaz (NFR-2, rapor 5.5).
    user_id         INTEGER REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    raw_text        TEXT    NOT NULL
                            CHECK (length(trim(raw_text)) BETWEEN 1 AND {MEAL_TEXT_MAX_LENGTH}),
    meal_time       TEXT    NOT NULL DEFAULT 'unknown'
                            CHECK (meal_time IN ({_sql_list(MEAL_TIMES)})),
    created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE IF NOT EXISTS MealItem (
    meal_item_id      INTEGER PRIMARY KEY,
    meal_id           INTEGER NOT NULL REFERENCES Meal(meal_id) ON DELETE CASCADE,
    -- Geçmişte kullanılmış bir gıda silinemez; aksi halde eski analizler izlenemez (NFR-1).
    food_id           INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE RESTRICT,
    matched_text      TEXT    NOT NULL,         -- metindeki orijinal ifade, örn. '1 kase mercimek'
    amount_g          REAL    CHECK (amount_g IS NULL OR amount_g > 0),
    portion_status    TEXT    NOT NULL CHECK (portion_status IN ({_sql_list(PORTION_STATUSES)})),
    portion_note      TEXT,                     -- örn. '1 kase ≈ 200 g varsayımı'
    match_confidence  REAL    NOT NULL CHECK (match_confidence BETWEEN 0 AND 1),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    -- Miktarı bilinmeyen kalem için gram uydurulmaz (rapor 5.2, senaryo D).
    CHECK ((portion_status = 'unknown') = (amount_g IS NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS AnalysisResult (
    result_id        INTEGER PRIMARY KEY,
    meal_id          INTEGER NOT NULL REFERENCES Meal(meal_id) ON DELETE CASCADE,
    -- Analiz anında kullanıcıya gösterilenin değişmez anlık görüntüsü (JSON).
    -- Kurallar veya besin değerleri sonradan güncellense bile eski yanıtın hangi
    -- verilerle üretildiği izlenebilir kalır (NFR-1).
    nutrient_summary TEXT    NOT NULL CHECK (CASE WHEN json_valid(nutrient_summary)
                                  THEN json_type(nutrient_summary) = 'object' ELSE 0 END),
    triggered_rules  TEXT    NOT NULL DEFAULT '[]'
                             CHECK (CASE WHEN json_valid(triggered_rules)
                                  THEN json_type(triggered_rules) = 'array' ELSE 0 END),
    response_text    TEXT    NOT NULL CHECK (length(trim(response_text)) > 0),
    created_at       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE INDEX IF NOT EXISTS idx_meal_user_created ON Meal(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_meal_item_meal ON MealItem(meal_id);
CREATE INDEX IF NOT EXISTS idx_meal_item_food ON MealItem(food_id);
CREATE INDEX IF NOT EXISTS idx_analysis_result_meal ON AnalysisResult(meal_id);

CREATE TABLE IF NOT EXISTS DayReset (
    user_id         INTEGER PRIMARY KEY REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    day             TEXT    NOT NULL,
    last_meal_id    INTEGER NOT NULL DEFAULT 0
) STRICT;
"""

RULE_TABLES = f"""
CREATE TABLE IF NOT EXISTS Source (
    source_id       INTEGER PRIMARY KEY,
    ref_key         TEXT    NOT NULL UNIQUE,
    title           TEXT    NOT NULL,
    authors         TEXT,
    publisher       TEXT,
    year            INTEGER CHECK (year IS NULL OR year BETWEEN 1900 AND 2100),
    url             TEXT    CHECK (url IS NULL OR url LIKE 'http%'),
    doi             TEXT,
    source_type     TEXT    NOT NULL CHECK (source_type IN ({_sql_list(SOURCE_TYPES)})),
    accessed_at     TEXT,
    CHECK (url IS NOT NULL OR doi IS NOT NULL)
) STRICT;

CREATE TABLE IF NOT EXISTS InteractionRule (
    rule_id           TEXT    PRIMARY KEY CHECK (rule_id GLOB 'R[0-9][0-9]*'),
    component_a       TEXT    NOT NULL,
    component_b       TEXT    NOT NULL,
    direction         TEXT    NOT NULL CHECK (direction IN ({_sql_list(RULE_DIRECTIONS)})),
    type_label        TEXT    NOT NULL,
    scope             TEXT    NOT NULL DEFAULT 'meal' CHECK (scope IN ({_sql_list(RULE_SCOPES)})),
    trigger_condition TEXT    NOT NULL
                              CHECK (CASE WHEN json_valid(trigger_condition)
                                     THEN json_type(trigger_condition) = 'object' ELSE 0 END),
    condition_text    TEXT    NOT NULL,
    effect_text       TEXT    NOT NULL CHECK (length(trim(effect_text)) > 0),
    limitation_text   TEXT,
    suggestion_text   TEXT,
    evidence_level    TEXT    NOT NULL CHECK (evidence_level IN ({_sql_list(EVIDENCE_LEVELS)})),
    status            TEXT    NOT NULL DEFAULT 'review'
                              CHECK (status IN ({_sql_list(RULE_STATUSES)})),
    version           INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    reviewed_at       TEXT,
    CHECK (component_a <> component_b),
    CHECK (status <> 'active' OR reviewed_at IS NOT NULL)
) STRICT;

CREATE TABLE IF NOT EXISTS RuleSource (
    rule_id         TEXT    NOT NULL REFERENCES InteractionRule(rule_id) ON DELETE CASCADE,
    source_id       INTEGER NOT NULL REFERENCES Source(source_id) ON DELETE RESTRICT,
    PRIMARY KEY (rule_id, source_id)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_rule_components ON InteractionRule(component_a, component_b);
CREATE INDEX IF NOT EXISTS idx_rule_source_source ON RuleSource(source_id);

CREATE TRIGGER IF NOT EXISTS trg_rule_insert_not_active
BEFORE INSERT ON InteractionRule
FOR EACH ROW WHEN NEW.status = 'active'
BEGIN
    SELECT RAISE(ABORT, 'Kural kaynak eklenmeden etkinleştirilemez');
END;

CREATE TRIGGER IF NOT EXISTS trg_rule_activate_requires_source
BEFORE UPDATE OF status ON InteractionRule
FOR EACH ROW WHEN NEW.status = 'active'
    AND NOT EXISTS (SELECT 1 FROM RuleSource WHERE rule_id = NEW.rule_id)
BEGIN
    SELECT RAISE(ABORT, 'Kural kaynak eklenmeden etkinleştirilemez');
END;

CREATE TRIGGER IF NOT EXISTS trg_rule_keep_last_source
BEFORE DELETE ON RuleSource
FOR EACH ROW WHEN
    (SELECT status FROM InteractionRule WHERE rule_id = OLD.rule_id) = 'active'
    AND (SELECT COUNT(*) FROM RuleSource WHERE rule_id = OLD.rule_id) = 1
BEGIN
    SELECT RAISE(ABORT, 'Etkin kuralın son kaynağı silinemez');
END;
"""

FOOD_DETAIL_TABLES = f"""
CREATE TABLE IF NOT EXISTS FoodPortion (
    food_id         INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    unit            TEXT    NOT NULL CHECK (length(trim(unit)) > 0),
    grams           REAL    NOT NULL CHECK (grams > 0),
    PRIMARY KEY (food_id, unit)
) STRICT;

CREATE TABLE IF NOT EXISTS FoodTag (
    food_id         INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    tag             TEXT    NOT NULL CHECK (tag IN ({_sql_list(FOOD_TAGS)})),
    source_id       INTEGER NOT NULL REFERENCES Source(source_id) ON DELETE RESTRICT,
    PRIMARY KEY (food_id, tag)
) STRICT;

CREATE TABLE IF NOT EXISTS FoodAllergen (
    food_id         INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    allergen        TEXT    NOT NULL CHECK (allergen IN ({_sql_list(ALLERGENS)})),
    certainty       TEXT    NOT NULL DEFAULT 'contains'
                            CHECK (certainty IN ({_sql_list(ALLERGEN_CERTAINTIES)})),
    PRIMARY KEY (food_id, allergen)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_food_tag_tag ON FoodTag(tag);
CREATE INDEX IF NOT EXISTS idx_food_allergen_allergen ON FoodAllergen(allergen);
"""

RECIPE_TABLES = """
CREATE TABLE IF NOT EXISTS Recipe (
    food_id         INTEGER PRIMARY KEY REFERENCES Food(food_id) ON DELETE CASCADE,
    yield_g         REAL    NOT NULL CHECK (yield_g > 0),
    note            TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS RecipeIngredient (
    recipe_id       INTEGER NOT NULL REFERENCES Recipe(food_id) ON DELETE CASCADE,
    ingredient_id   INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE RESTRICT,
    grams           REAL    NOT NULL CHECK (grams > 0),
    PRIMARY KEY (recipe_id, ingredient_id),
    CHECK (recipe_id <> ingredient_id)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_recipe_ingredient_ingredient ON RecipeIngredient(ingredient_id);
"""

REFERENCE_TABLES = f"""
CREATE TABLE IF NOT EXISTS NutrientReference (
    reference_id    INTEGER PRIMARY KEY,
    nutrient_id     INTEGER NOT NULL REFERENCES Nutrient(nutrient_id) ON DELETE CASCADE,
    sex             TEXT    NOT NULL CHECK (sex IN ({_sql_list(SEXES)})),
    life_stage      TEXT    NOT NULL DEFAULT 'none'
                            CHECK (life_stage IN ({_sql_list(LIFE_STAGES)})),
    age_min         INTEGER NOT NULL CHECK (age_min >= {AGE_RANGE[0]}),
    age_max         INTEGER CHECK (age_max IS NULL OR age_max >= age_min),
    ref_type        TEXT    NOT NULL CHECK (ref_type IN ({_sql_list(REFERENCE_TYPES)})),
    amount          REAL    NOT NULL CHECK (amount >= 0),
    unit            TEXT    NOT NULL CHECK (unit IN ({_sql_list(REFERENCE_UNITS)})),
    applies_to      TEXT    NOT NULL DEFAULT 'total_intake'
                            CHECK (applies_to IN ({_sql_list(REFERENCE_SCOPES)})),
    source_id       INTEGER NOT NULL REFERENCES Source(source_id) ON DELETE RESTRICT,
    note            TEXT,
    UNIQUE (nutrient_id, sex, life_stage, age_min, ref_type),
    CHECK (life_stage = 'none' OR sex = 'female')
) STRICT;

CREATE INDEX IF NOT EXISTS idx_nutrient_reference_group
    ON NutrientReference(sex, life_stage, age_min, age_max);
"""

CONDITION_TABLES = f"""
CREATE TABLE IF NOT EXISTS LabelTag (
    code            TEXT    PRIMARY KEY,
    name            TEXT    NOT NULL,
    kind            TEXT    NOT NULL CHECK (kind IN ({_sql_list(LABEL_TAG_KINDS)})),
    source_id       INTEGER REFERENCES Source(source_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE IF NOT EXISTS LabelThreshold (
    code                TEXT    PRIMARY KEY,
    name                TEXT    NOT NULL,
    high_above          REAL    NOT NULL CHECK (high_above > 0),
    portion_high_above  REAL    NOT NULL CHECK (portion_high_above > 0),
    low_max             REAL    NOT NULL CHECK (low_max > 0 AND low_max < high_above),
    source_id           INTEGER NOT NULL REFERENCES Source(source_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE IF NOT EXISTS HealthCondition (
    code            TEXT    PRIMARY KEY,
    name            TEXT    NOT NULL UNIQUE,
    kind            TEXT    NOT NULL CHECK (kind IN ({_sql_list(CONDITION_KINDS)})),
    summary         TEXT    NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS ConditionAlias (
    alias           TEXT    PRIMARY KEY CHECK (length(trim(alias)) > 0),
    condition_code  TEXT    NOT NULL REFERENCES HealthCondition(code) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS ConditionRule (
    rule_id         TEXT    PRIMARY KEY,
    condition_code  TEXT    NOT NULL REFERENCES HealthCondition(code) ON DELETE CASCADE,
    target_type     TEXT    NOT NULL CHECK (target_type IN ({_sql_list(CONDITION_TARGET_TYPES)})),
    level           TEXT    NOT NULL CHECK (level IN ({_sql_list(CONDITION_LEVELS)})),
    message         TEXT    NOT NULL CHECK (length(trim(message)) > 0),
    source_id       INTEGER NOT NULL REFERENCES Source(source_id) ON DELETE RESTRICT,
    evidence        TEXT    NOT NULL CHECK (length(trim(evidence)) > 0)
) STRICT;

CREATE TABLE IF NOT EXISTS ConditionRuleTarget (
    rule_id         TEXT    NOT NULL REFERENCES ConditionRule(rule_id) ON DELETE CASCADE,
    target          TEXT    NOT NULL,
    PRIMARY KEY (rule_id, target)
) STRICT;

CREATE TABLE IF NOT EXISTS FoodLabelTag (
    food_id         INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    tag             TEXT    NOT NULL REFERENCES LabelTag(code) ON DELETE CASCADE,
    certainty       TEXT    NOT NULL CHECK (certainty IN ({_sql_list(ALLERGEN_CERTAINTIES)})),
    share           REAL    NOT NULL CHECK (share > 0 AND share <= 1),
    PRIMARY KEY (food_id, tag)
) STRICT;

CREATE TABLE IF NOT EXISTS UserCondition (
    user_id         INTEGER NOT NULL REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    condition_code  TEXT    NOT NULL REFERENCES HealthCondition(code) ON DELETE RESTRICT,
    PRIMARY KEY (user_id, condition_code)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_condition_rule_condition ON ConditionRule(condition_code);
CREATE INDEX IF NOT EXISTS idx_food_label_tag_tag ON FoodLabelTag(tag);
"""

LABEL_TABLES = f"""
CREATE TABLE IF NOT EXISTS LabelIngredient (
    ingredient_id   INTEGER PRIMARY KEY,
    name            TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    e_code          TEXT    UNIQUE,
    description     TEXT,
    permitted       INTEGER NOT NULL DEFAULT 1 CHECK (permitted IN (0, 1)),
    vegan           TEXT    CHECK (vegan IS NULL OR vegan IN ({_sql_list(DIET_SUITABILITY)})),
    vegetarian      TEXT    CHECK (vegetarian IS NULL OR vegetarian IN ({_sql_list(DIET_SUITABILITY)})),
    source_id       INTEGER REFERENCES Source(source_id) ON DELETE RESTRICT,
    note            TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS LabelIngredientAlias (
    ingredient_id   INTEGER NOT NULL REFERENCES LabelIngredient(ingredient_id) ON DELETE CASCADE,
    alias           TEXT    NOT NULL CHECK (length(trim(alias)) > 0),
    PRIMARY KEY (ingredient_id, alias)
) STRICT;

CREATE TABLE IF NOT EXISTS LabelIngredientTag (
    ingredient_id   INTEGER NOT NULL REFERENCES LabelIngredient(ingredient_id) ON DELETE CASCADE,
    tag             TEXT    NOT NULL REFERENCES LabelTag(code) ON DELETE RESTRICT,
    PRIMARY KEY (ingredient_id, tag)
) STRICT;

CREATE TABLE IF NOT EXISTS LabelFunction (
    code            TEXT    PRIMARY KEY,
    name            TEXT    NOT NULL UNIQUE,
    description     TEXT    NOT NULL CHECK (length(trim(description)) > 0),
    source_id       INTEGER NOT NULL REFERENCES Source(source_id) ON DELETE RESTRICT
) STRICT;

CREATE TABLE IF NOT EXISTS LabelFunctionAlias (
    alias           TEXT    PRIMARY KEY CHECK (length(trim(alias)) > 0),
    function_code   TEXT    NOT NULL REFERENCES LabelFunction(code) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS LabelIngredientFunction (
    ingredient_id   INTEGER NOT NULL REFERENCES LabelIngredient(ingredient_id) ON DELETE CASCADE,
    function_code   TEXT    NOT NULL REFERENCES LabelFunction(code) ON DELETE CASCADE,
    PRIMARY KEY (ingredient_id, function_code)
) STRICT;

CREATE TABLE IF NOT EXISTS LabelExplanation (
    term_key        TEXT    PRIMARY KEY CHECK (length(term_key) > 0),
    term            TEXT    NOT NULL,
    recognized      INTEGER NOT NULL CHECK (recognized IN (0, 1)),
    description     TEXT    NOT NULL,
    tags            TEXT    NOT NULL CHECK (json_valid(tags)),
    model           TEXT    NOT NULL,
    created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE IF NOT EXISTS LabelRequestCount (
    day             TEXT    PRIMARY KEY,
    requests        INTEGER NOT NULL CHECK (requests > 0)
) STRICT;
"""

FOOD_FAMILY_TABLES = f"""
CREATE TABLE IF NOT EXISTS FoodFamily (
    family_id       INTEGER PRIMARY KEY,
    name            TEXT    NOT NULL UNIQUE,
    base_food_id    INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    portion_food_id INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE,
    filling_share   REAL    CHECK (filling_share IS NULL OR filling_share BETWEEN 0.01 AND 0.9),
    share_source    TEXT,
    CHECK ((filling_share IS NULL) = (share_source IS NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS FoodFamilyTerm (
    term            TEXT    PRIMARY KEY CHECK (length(trim(term)) > 0),
    family_id       INTEGER NOT NULL REFERENCES FoodFamily(family_id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS FoodFamilyFilling (
    family_id       INTEGER NOT NULL REFERENCES FoodFamily(family_id) ON DELETE CASCADE,
    category        TEXT    NOT NULL CHECK (category IN ({_sql_list(FOOD_CATEGORIES)})),
    PRIMARY KEY (family_id, category)
) STRICT;

CREATE TABLE IF NOT EXISTS FoodTermDefault (
    term            TEXT    PRIMARY KEY CHECK (length(trim(term)) > 0),
    food_id         INTEGER NOT NULL REFERENCES Food(food_id) ON DELETE CASCADE
) STRICT;
"""

DEVICE_TABLES = """
CREATE TABLE IF NOT EXISTS Device (
    device_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash      TEXT    NOT NULL UNIQUE,
    created_day     TEXT    NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS DeviceProfile (
    user_id         INTEGER PRIMARY KEY REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    device_id       INTEGER NOT NULL REFERENCES Device(device_id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS DeviceRequestCount (
    device_id       INTEGER NOT NULL,
    kind            TEXT    NOT NULL CHECK (kind IN ('label', 'chat')),
    day             TEXT    NOT NULL,
    requests        INTEGER NOT NULL CHECK (requests > 0),
    PRIMARY KEY (device_id, kind, day)
) STRICT;

CREATE INDEX IF NOT EXISTS idx_device_day ON Device(created_day);
CREATE INDEX IF NOT EXISTS idx_device_profile_device ON DeviceProfile(device_id);
"""

SCHEMA_PARTS: tuple[str, ...] = (
    FOOD_TABLES,
    PROFILE_TABLES,
    MEAL_TABLES,
    RULE_TABLES,
    FOOD_DETAIL_TABLES,
    RECIPE_TABLES,
    FOOD_FAMILY_TABLES,
    REFERENCE_TABLES,
    CONDITION_TABLES,
    LABEL_TABLES,
    DEVICE_TABLES,
)


def create_schema(conn: sqlite3.Connection) -> None:
    for part in SCHEMA_PARTS:
        conn.executescript(part)


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return {row["name"] for row in rows}
