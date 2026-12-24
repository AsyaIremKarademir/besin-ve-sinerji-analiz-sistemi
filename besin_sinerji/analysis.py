from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from besin_sinerji.data.models import UserProfile
from besin_sinerji.nutrition.calculation import ItemNutrients, MealNutrients, calculate_meal
from besin_sinerji.nutrition.comparison import MealComparison, compare_meal, summary_dict
from besin_sinerji.profile.energy import EnergyEstimate, estimate_energy
from besin_sinerji.response.generator import Response, build_response
from besin_sinerji.rules.checks import CheckResult, run_checks
from besin_sinerji.rules.engine import RuleEvaluation, evaluate_rules
from besin_sinerji.text.parser import MealParse, parse_meal


@dataclass(frozen=True)
class MealAnalysis:
    parse: MealParse
    meal: MealNutrients
    comparison: MealComparison
    energy: EnergyEstimate
    rules: RuleEvaluation
    checks: CheckResult
    response: Response

    @property
    def text(self) -> str:
        return self.response.to_text()

    def triggered_rules(self) -> list[dict]:
        return [
            {
                "rule_id": m.rule_id,
                "direction": m.rule.direction,
                "foods": list(m.foods),
                "nutrients": {n.code: n.amount for n in m.nutrients},
                "profile_fields": list(m.profile_fields),
            }
            for m in self.rules.matches
        ]

    def summary(self) -> dict:
        data = summary_dict(self.meal, self.comparison)
        data["meal_time"] = self.parse.meal_time
        data["warnings"] = [
            {"kind": w.kind, "severity": w.severity, "code": w.code, "message": w.message, "source_ids": list(w.source_ids)}
            for w in self.checks.warnings
        ]
        data["clarifications"] = list(self.parse.warnings)
        data["estimates"] = list(self.parse.estimates)
        return data


def analyze_text(conn: sqlite3.Connection, text: str, profile: UserProfile) -> MealAnalysis:
    return analyze_parse(conn, parse_meal(conn, text), profile)


def analyze_parse(conn: sqlite3.Connection, parse: MealParse, profile: UserProfile) -> MealAnalysis:
    items = [i.to_meal_item() for i in parse.items if i.food_id is not None]
    meal = calculate_meal(conn, items)
    energy = estimate_energy(profile)
    comparison = compare_meal(conn, meal, profile, energy)
    rules = evaluate_rules(conn, meal, comparison, profile)
    unmeasured = [ItemNutrients(i.food_id, i.food_name or i.matched_text, 0.0, {}) for i in items if i.amount_g is None]
    checks = run_checks(conn, [*meal.items, *unmeasured], profile, comparison)
    response = build_response(conn, meal, comparison, rules, checks, energy, parse)
    return MealAnalysis(parse, meal, comparison, energy, rules, checks, response)
