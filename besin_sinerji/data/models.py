from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Nutrient:
    nutrient_id: int
    code: str
    name: str
    unit: str
    category: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Nutrient:
        return cls(row["nutrient_id"], row["code"], row["name"], row["unit"], row["category"])


@dataclass(frozen=True)
class Food:
    food_id: int
    name: str
    category: str
    source: str
    source_ref: str | None = None
    source_version: str | None = None
    note: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Food:
        return cls(
            row["food_id"],
            row["name"],
            row["category"],
            row["source"],
            row["source_ref"],
            row["source_version"],
            row["note"],
        )


@dataclass(frozen=True)
class FoodFamily:
    name: str
    terms: tuple[str, ...]
    base_food_id: int
    portion_food_id: int
    filling_share: float | None = None
    share_source: str | None = None
    filling_categories: frozenset[str] = frozenset()


@dataclass(frozen=True)
class NutrientValue:
    code: str
    name: str
    unit: str
    amount_per_100g: float | None
    status: str
    source_note: str | None = None

    @property
    def is_missing(self) -> bool:
        return self.amount_per_100g is None


@dataclass(frozen=True)
class RecipeIngredient:
    food_id: int
    name: str
    grams: float


@dataclass(frozen=True)
class Recipe:
    food_id: int
    name: str
    yield_g: float
    ingredients: tuple[RecipeIngredient, ...]
    note: str | None = None

    @property
    def total_ingredient_g(self) -> float:
        return sum(i.grams for i in self.ingredients)


@dataclass(frozen=True)
class Allergy:
    allergen: str
    kind: str = "allergy"
    note: str | None = None


@dataclass(frozen=True)
class UserProfile:
    age: int
    sex: str
    height_cm: float
    weight_kg: float
    activity_level: str
    life_stage: str = "none"
    diet_pattern: str = "omnivore"
    goal: str = "general"
    health_context: str | None = None
    display_name: str | None = None
    allergies: tuple[Allergy, ...] = ()
    conditions: tuple[str, ...] = ()
    user_id: int | None = None
    created_at: str | None = None
    updated_at: str | None = None

    @property
    def allergens(self) -> set[str]:
        return {a.allergen for a in self.allergies}


@dataclass(frozen=True)
class ConditionRule:
    rule_id: str
    target_type: str
    targets: tuple[str, ...]
    level: str
    message: str
    source_id: int
    evidence: str


@dataclass(frozen=True)
class Condition:
    code: str
    name: str
    kind: str
    summary: str
    aliases: tuple[str, ...] = ()
    rules: tuple[ConditionRule, ...] = ()


@dataclass(frozen=True)
class FoodLabelTag:
    tag: str
    certainty: str
    share: float


@dataclass(frozen=True)
class LabelFunction:
    code: str
    name: str
    aliases: tuple[str, ...]
    description: str
    source_id: int


@dataclass(frozen=True)
class LabelIngredient:
    name: str
    aliases: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    e_code: str | None = None
    functions: tuple[str, ...] = ()
    description: str | None = None
    permitted: bool = True
    vegan: str | None = None
    vegetarian: str | None = None
    source_id: int | None = None
    note: str | None = None


@dataclass(frozen=True)
class LabelExplanation:
    term: str
    recognized: bool
    description: str
    tags: tuple[str, ...]
    model: str


@dataclass(frozen=True)
class LabelThreshold:
    code: str
    name: str
    high_above: float
    portion_high_above: float
    low_max: float
    source_id: int


@dataclass(frozen=True)
class MealItem:
    food_id: int
    matched_text: str
    portion_status: str
    match_confidence: float
    amount_g: float | None = None
    portion_note: str | None = None
    confirmed_by_user: bool = False
    meal_item_id: int | None = None
    food_name: str | None = None


@dataclass(frozen=True)
class Meal:
    meal_id: int
    raw_text: str
    meal_time: str
    created_at: str
    user_id: int | None = None
    items: tuple[MealItem, ...] = ()

    @property
    def needs_clarification(self) -> bool:
        return any(i.portion_status == "unknown" for i in self.items)


@dataclass(frozen=True)
class AnalysisRecord:
    result_id: int
    meal_id: int
    nutrient_summary: dict
    triggered_rules: list
    response_text: str
    created_at: str


@dataclass(frozen=True)
class NutrientReference:
    nutrient_code: str
    ref_type: str
    amount: float
    unit: str
    sex: str
    life_stage: str
    age_min: int
    age_max: int | None
    applies_to: str
    source_id: int
    note: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> NutrientReference:
        return cls(
            nutrient_code=row["code"],
            ref_type=row["ref_type"],
            amount=row["amount"],
            unit=row["unit"],
            sex=row["sex"],
            life_stage=row["life_stage"],
            age_min=row["age_min"],
            age_max=row["age_max"],
            applies_to=row["applies_to"],
            source_id=row["source_id"],
            note=row["note"],
        )


@dataclass(frozen=True)
class InteractionRule:
    rule_id: str
    component_a: str
    component_b: str
    direction: str
    type_label: str
    scope: str
    trigger_condition: dict
    condition_text: str
    effect_text: str
    evidence_level: str
    status: str
    version: int = 1
    limitation_text: str | None = None
    suggestion_text: str | None = None
    reviewed_at: str | None = None
    source_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class Source:
    source_id: int
    ref_key: str
    title: str
    source_type: str
    authors: str | None = None
    publisher: str | None = None
    year: int | None = None
    url: str | None = None
    doi: str | None = None
    accessed_at: str | None = None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Source:
        return cls(
            source_id=row["source_id"],
            ref_key=row["ref_key"],
            title=row["title"],
            source_type=row["source_type"],
            authors=row["authors"],
            publisher=row["publisher"],
            year=row["year"],
            url=row["url"],
            doi=row["doi"],
            accessed_at=row["accessed_at"],
        )

    @property
    def citation(self) -> str:
        head = self.authors or self.publisher
        if self.year:
            head = f"{head} ({self.year})"
        parts = [head, self.title]
        if self.authors and self.publisher:
            parts.append(self.publisher)
        link = f"https://doi.org/{self.doi}" if self.doi else self.url
        return f"[{self.source_id}] " + ". ".join(p for p in parts if p) + f". {link}"
