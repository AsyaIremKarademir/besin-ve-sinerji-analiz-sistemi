from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from besin_sinerji.data import food_repository, rule_repository
from besin_sinerji.data.models import InteractionRule, Source, UserProfile
from besin_sinerji.nutrition.calculation import MealNutrients
from besin_sinerji.nutrition.comparison import MealComparison
from besin_sinerji.rules.conditions import active_conditions
from besin_sinerji.text.normalize import fold, normalize

PRESENCE_SHARE = 0.10
DIRECTION_ORDER = {"caution": 0, "reducing": 1, "conditional": 2, "supportive": 3, "context": 4}


@dataclass(frozen=True)
class NutrientEvidence:
    code: str
    name: str
    amount: float
    unit: str
    threshold: float


@dataclass(frozen=True)
class RuleContext:
    profile: UserProfile
    scope: str
    tag_foods: Mapping[str, tuple[str, ...]]
    amounts: Mapping[str, float | None]
    thresholds: Mapping[str, float]
    names: Mapping[str, tuple[str, str]]
    condition_text: str = ""

    @property
    def health_text(self) -> str:
        return fold(normalize(f"{self.profile.health_context or ''} {self.condition_text}"))


@dataclass
class _Trace:
    foods: dict[str, tuple[str, ...]] = field(default_factory=dict)
    nutrients: dict[str, NutrientEvidence] = field(default_factory=dict)
    profile: list[str] = field(default_factory=list)
    unknown: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class RuleMatch:
    rule: InteractionRule
    sources: tuple[Source, ...]
    tag_foods: dict[str, tuple[str, ...]]
    nutrients: tuple[NutrientEvidence, ...]
    profile_fields: tuple[str, ...]

    @property
    def rule_id(self) -> str:
        return self.rule.rule_id

    @property
    def foods(self) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        for labels in self.tag_foods.values():
            seen.update(dict.fromkeys(labels))
        return tuple(seen)


@dataclass(frozen=True)
class RuleEvaluation:
    matches: tuple[RuleMatch, ...]
    unevaluated: dict[str, tuple[str, ...]]

    def by_direction(self, direction: str) -> list[RuleMatch]:
        return [m for m in self.matches if m.rule.direction == direction]

    @property
    def rule_ids(self) -> list[str]:
        return [m.rule_id for m in self.matches]


def nutrient_threshold(target: float | None, minimum: float | None) -> float:
    if minimum is not None:
        return float(minimum)
    if target:
        return round(target * PRESENCE_SHARE, 3)
    return 0.0


def build_context(
    conn: sqlite3.Connection,
    meal: MealNutrients,
    comparison: MealComparison,
    profile: UserProfile,
) -> RuleContext:
    food_ids = [i.food_id for i in meal.items]
    tags = food_repository.get_tags_for_foods(conn, food_ids)
    tag_foods: dict[str, list[str]] = {}
    for item in meal.items:
        for tag in sorted(tags.get(item.food_id, ())):
            labels = tag_foods.setdefault(tag, [])
            if item.label not in labels:
                labels.append(item.label)
    amounts = {code: total.amount for code, total in meal.totals.items()}
    thresholds = {
        code: c.target_amount
        for code, c in comparison.nutrients.items()
        if c.target_amount is not None
    }
    names = {code: (total.name, total.unit) for code, total in meal.totals.items()}
    return RuleContext(
        profile=profile,
        scope=comparison.scope,
        tag_foods={tag: tuple(labels) for tag, labels in tag_foods.items()},
        amounts=amounts,
        thresholds=thresholds,
        names=names,
        condition_text=" ".join(a for c in active_conditions(conn, profile) for a in (c.name, *c.aliases)),
    )


def _check(node: Mapping, ctx: RuleContext, trace: _Trace) -> bool:
    if "all" in node:
        return all([_check(child, ctx, trace) for child in node["all"]])
    if "any" in node:
        return any([_check(child, ctx, trace) for child in node["any"]])
    if "tag" in node:
        foods = ctx.tag_foods.get(node["tag"], ())
        if foods:
            trace.foods[node["tag"]] = foods
        return bool(foods)
    if "nutrient" in node:
        return _check_nutrient(node, ctx, trace)
    if "profile" in node:
        return _check_profile(node, ctx.profile, trace)
    if "health_context_any" in node:
        text = ctx.health_text
        words = [fold(normalize(w)) for w in node["health_context_any"]]
        hit = bool(text) and any(w and w in text for w in words)
        if hit:
            trace.profile.append("health_context")
        return hit
    raise ValueError(f"Tanınmayan koşul: {sorted(node)}")


def _check_nutrient(node: Mapping, ctx: RuleContext, trace: _Trace) -> bool:
    code = node["nutrient"]
    amount = ctx.amounts.get(code)
    if amount is None:
        trace.unknown.add(code)
        return False
    threshold = nutrient_threshold(ctx.thresholds.get(code), node.get("min"))
    hit = amount >= threshold if threshold > 0 else amount > 0
    if hit:
        name, unit = ctx.names.get(code, (code, ""))
        trace.nutrients[code] = NutrientEvidence(code, name, amount, unit, threshold)
    return hit


def _check_profile(node: Mapping, profile: UserProfile, trace: _Trace) -> bool:
    field_name = node["profile"]
    value = getattr(profile, field_name)
    if field_name == "age":
        hit = ("min" not in node or value >= node["min"]) and ("max" not in node or value <= node["max"])
    else:
        hit = value in node["in"]
    if hit:
        trace.profile.append(field_name)
    return hit


def evaluate_rule(rule: InteractionRule, ctx: RuleContext) -> tuple[bool, _Trace]:
    trace = _Trace()
    return _check(rule.trigger_condition, ctx, trace), trace


def evaluate_rules(
    conn: sqlite3.Connection,
    meal: MealNutrients,
    comparison: MealComparison,
    profile: UserProfile,
    rules: Iterable[InteractionRule] | None = None,
) -> RuleEvaluation:
    ctx = build_context(conn, meal, comparison, profile)
    rules = rule_repository.list_rules(conn) if rules is None else [r for r in rules if r.status == "active"]
    sources: dict[int, Source] = {}
    matches: list[RuleMatch] = []
    unevaluated: dict[str, tuple[str, ...]] = {}
    for rule in rules:
        hit, trace = evaluate_rule(rule, ctx)
        if not hit:
            if trace.unknown:
                unevaluated[rule.rule_id] = tuple(sorted(trace.unknown))
            continue
        for source_id in rule.source_ids:
            if source_id not in sources:
                sources[source_id] = rule_repository.get_source(conn, source_id)
        matches.append(
            RuleMatch(
                rule=rule,
                sources=tuple(sources[s] for s in rule.source_ids),
                tag_foods=dict(trace.foods),
                nutrients=tuple(trace.nutrients.values()),
                profile_fields=tuple(dict.fromkeys(trace.profile)),
            )
        )
    matches.sort(key=lambda m: (DIRECTION_ORDER.get(m.rule.direction, 9), int(m.rule_id[1:])))
    return RuleEvaluation(tuple(matches), unevaluated)
