export const USER_MIGRATIONS: readonly string[] = [
  `
CREATE TABLE UserProfile (
    user_id         INTEGER PRIMARY KEY,
    display_name    TEXT    CHECK (display_name IS NULL OR length(display_name) <= 50),
    age             INTEGER NOT NULL CHECK (age BETWEEN 18 AND 120),
    sex             TEXT    NOT NULL CHECK (sex IN ('female', 'male')),
    life_stage      TEXT    NOT NULL DEFAULT 'none' CHECK (life_stage IN ('none', 'pregnant', 'lactating')),
    height_cm       REAL    NOT NULL CHECK (height_cm BETWEEN 100 AND 250),
    weight_kg       REAL    NOT NULL CHECK (weight_kg BETWEEN 30 AND 300),
    activity_level  TEXT    NOT NULL CHECK (activity_level IN ('sedentary', 'low_active', 'active', 'very_active')),
    diet_pattern    TEXT    NOT NULL DEFAULT 'omnivore'
                            CHECK (diet_pattern IN ('omnivore', 'vegetarian', 'vegan', 'pescatarian')),
    goal            TEXT    NOT NULL DEFAULT 'general' CHECK (goal IN ('general', 'maintain', 'lose', 'gain')),
    health_context  TEXT    CHECK (health_context IS NULL OR length(health_context) <= 200),
    created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (life_stage = 'none' OR sex = 'female')
) STRICT;

CREATE TABLE UserAllergy (
    user_id         INTEGER NOT NULL REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    allergen        TEXT    NOT NULL CHECK (allergen IN ('gluten', 'milk', 'lactose', 'egg', 'peanut', 'tree_nut',
                            'soy', 'fish', 'shellfish', 'sesame', 'mustard', 'celery', 'sulfite')),
    kind            TEXT    NOT NULL DEFAULT 'allergy' CHECK (kind IN ('allergy', 'intolerance')),
    note            TEXT    CHECK (note IS NULL OR length(note) <= 100),
    PRIMARY KEY (user_id, allergen)
) STRICT;

CREATE TABLE UserCondition (
    user_id         INTEGER NOT NULL REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    condition_code  TEXT    NOT NULL,
    PRIMARY KEY (user_id, condition_code)
) STRICT;

CREATE TRIGGER trg_user_profile_updated_at
AFTER UPDATE ON UserProfile
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE UserProfile SET updated_at = CURRENT_TIMESTAMP WHERE user_id = NEW.user_id;
END;

CREATE TABLE Meal (
    meal_id         INTEGER PRIMARY KEY,
    user_id         INTEGER REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    raw_text        TEXT    NOT NULL CHECK (length(trim(raw_text)) BETWEEN 1 AND 1000),
    meal_time       TEXT    NOT NULL DEFAULT 'unknown'
                            CHECK (meal_time IN ('breakfast', 'lunch', 'dinner', 'snack', 'unknown')),
    created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE MealItem (
    meal_item_id      INTEGER PRIMARY KEY,
    meal_id           INTEGER NOT NULL REFERENCES Meal(meal_id) ON DELETE CASCADE,
    food_name         TEXT    NOT NULL,
    matched_text      TEXT    NOT NULL,
    amount_g          REAL    CHECK (amount_g IS NULL OR amount_g > 0),
    portion_status    TEXT    NOT NULL CHECK (portion_status IN ('given', 'estimated', 'unknown')),
    portion_note      TEXT,
    match_confidence  REAL    NOT NULL CHECK (match_confidence BETWEEN 0 AND 1),
    confirmed_by_user INTEGER NOT NULL DEFAULT 0 CHECK (confirmed_by_user IN (0, 1)),
    CHECK ((portion_status = 'unknown') = (amount_g IS NULL))
) STRICT;

CREATE TABLE AnalysisResult (
    result_id        INTEGER PRIMARY KEY,
    meal_id          INTEGER NOT NULL REFERENCES Meal(meal_id) ON DELETE CASCADE,
    nutrient_summary TEXT    NOT NULL CHECK (CASE WHEN json_valid(nutrient_summary)
                                  THEN json_type(nutrient_summary) = 'object' ELSE 0 END),
    triggered_rules  TEXT    NOT NULL DEFAULT '[]' CHECK (CASE WHEN json_valid(triggered_rules)
                                  THEN json_type(triggered_rules) = 'array' ELSE 0 END),
    response_text    TEXT    NOT NULL CHECK (length(trim(response_text)) > 0),
    created_at       TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE INDEX idx_meal_user_created ON Meal(user_id, created_at);
CREATE INDEX idx_meal_item_meal ON MealItem(meal_id);
CREATE INDEX idx_analysis_result_meal ON AnalysisResult(meal_id);

CREATE TABLE DayReset (
    user_id         INTEGER PRIMARY KEY REFERENCES UserProfile(user_id) ON DELETE CASCADE,
    day             TEXT    NOT NULL,
    last_meal_id    INTEGER NOT NULL DEFAULT 0
) STRICT;

CREATE TABLE LabelExplanation (
    term_key        TEXT    PRIMARY KEY CHECK (length(term_key) > 0),
    term            TEXT    NOT NULL,
    recognized      INTEGER NOT NULL CHECK (recognized IN (0, 1)),
    description     TEXT    NOT NULL,
    tags            TEXT    NOT NULL CHECK (json_valid(tags)),
    model           TEXT    NOT NULL,
    created_at      TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE LabelRequestCount (
    day             TEXT    PRIMARY KEY,
    requests        INTEGER NOT NULL CHECK (requests > 0)
) STRICT;
`,
];
