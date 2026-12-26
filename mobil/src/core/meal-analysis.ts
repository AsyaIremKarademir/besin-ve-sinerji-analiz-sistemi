import type { ProfileInput } from '@/api/types';

import { listConditions } from './conditions';
import type { Database } from './database';
import { type Checks, runChecks } from './meal-checks';
import { findPairs, matchedFoods, type PairMatch } from './meal-pairs';
import { isKnown, mealEstimates, type MealParse, mealQuestions } from './meal-parser';
import { buildResponse, type Response } from './meal-response';
import { calculateMeal, compareMeal, type Comparison, type Meal } from './nutrition';

export type Analysis = {
  parse: MealParse;
  meal: Meal;
  comparison: Comparison;
  pairs: PairMatch[];
  checks: Checks;
  response: Response;
};

export async function analyzeMeal(catalog: Database, parse: MealParse, profile: ProfileInput): Promise<Analysis> {
  const items = parse.items.filter(isKnown).map(({ foodId, label, grams }) => ({ foodId, label, grams }));
  const meal = await calculateMeal(catalog, items);
  const comparison = await compareMeal(catalog, meal, profile);
  const conditions = await listConditions(catalog);
  const pairs = await findPairs(catalog, meal, comparison, profile, conditions);
  const unmeasured = items.filter((i) => i.grams === null).map((i) => ({ ...i, grams: 0, values: new Map() }));
  const checks = await runChecks(catalog, [...meal.foods, ...unmeasured], profile, conditions, comparison);
  const response = await buildResponse(catalog, parse, meal, comparison, pairs, checks);
  return { parse, meal, comparison, pairs, checks, response };
}

export function analysisSummary({ parse, meal, comparison, checks }: Analysis) {
  return {
    scope: 'meal',
    total_g: meal.grams,
    items: meal.foods.map((f) => ({ food_id: f.foodId, label: f.label, amount_g: f.grams })),
    excluded_items: meal.excluded,
    nutrients: Object.fromEntries(comparison.nutrients.map((n) => [n.code, n])),
    energy: comparison.energy,
    macros: comparison.macros,
    notes: comparison.notes,
    meal_time: parse.mealTime,
    warnings: checks.warnings.map(({ foods, ...warning }) => warning),
    clarifications: mealQuestions(parse),
    estimates: mealEstimates(parse),
  };
}

export type MealSummary = ReturnType<typeof analysisSummary>;

export const triggeredRules = ({ pairs }: Analysis) =>
  pairs.map((match) => ({
    rule_id: match.rule.id,
    direction: match.rule.direction,
    foods: matchedFoods(match),
    nutrients: Object.fromEntries(match.nutrients.map((n) => [n.code, n.amount])),
    profile_fields: match.profileFields,
  }));
