import type { ProfileInput } from '@/api/types';

import { activeCodes, type HealthCondition } from './conditions';
import type { Database } from './database';
import { listPairRules, type PairRule, tagsOf, type Trigger } from './food-store';
import { round } from './format';
import { fold, normalize } from './normalize';
import type { Comparison, Meal } from './nutrition';

type Evidence = { code: string; name: string; amount: number; unit: string };
export type PairMatch = {
  rule: PairRule;
  tagFoods: Map<string, string[]>;
  nutrients: Evidence[];
  profileFields: string[];
};
type Trace = { tagFoods: Map<string, string[]>; nutrients: Map<string, Evidence>; profileFields: Set<string> };
type Context = {
  profile: ProfileInput;
  tagFoods: Map<string, string[]>;
  totals: Meal['totals'];
  targets: Map<string, number | null>;
  healthText: string;
};

const PRESENCE_SHARE = 0.1;
const DIRECTIONS = ['caution', 'reducing', 'conditional', 'supportive', 'context'];

export const matchedFoods = ({ tagFoods }: PairMatch) => [...new Set([...tagFoods.values()].flat())];
export const inDirection = (matches: PairMatch[], direction: string) =>
  matches.filter((m) => m.rule.direction === direction);

function checkNutrient(code: string, minimum: number | undefined, context: Context, trace: Trace): boolean {
  const total = context.totals.get(code);
  if (!total || total.amount === null) return false;
  const target = context.targets.get(code);
  const threshold = minimum ?? (target ? round(target * PRESENCE_SHARE, 3) : 0);
  const hit = threshold > 0 ? total.amount >= threshold : total.amount > 0;
  if (hit) trace.nutrients.set(code, { code, name: total.name, amount: total.amount, unit: total.unit });
  return hit;
}

function check(node: Trigger, context: Context, trace: Trace): boolean {
  if (node.all) return node.all.map((child) => check(child, context, trace)).every(Boolean);
  if (node.any) return node.any.map((child) => check(child, context, trace)).some(Boolean);
  if (node.tag) {
    const foods = context.tagFoods.get(node.tag);
    if (foods) trace.tagFoods.set(node.tag, foods);
    return foods !== undefined;
  }
  if (node.nutrient) return checkNutrient(node.nutrient, node.min, context, trace);
  if (node.profile) {
    const value = context.profile[node.profile];
    const hit =
      typeof value === 'number'
        ? value >= (node.min ?? -Infinity) && value <= (node.max ?? Infinity)
        : node.in!.includes(value);
    if (hit) trace.profileFields.add(node.profile);
    return hit;
  }
  if (node.health_context_any) {
    const hit = node.health_context_any.some((word) => context.healthText.includes(fold(normalize(word))));
    if (hit) trace.profileFields.add('health_context');
    return hit;
  }
  throw new Error(`Tanınmayan koşul: ${Object.keys(node).join(', ')}`);
}

export async function findPairs(
  catalog: Database,
  meal: Meal,
  comparison: Comparison,
  profile: ProfileInput,
  conditions: HealthCondition[],
): Promise<PairMatch[]> {
  const tags = await tagsOf(
    catalog,
    meal.foods.map((f) => f.foodId),
  );
  const tagFoods = new Map<string, string[]>();
  for (const { foodId, label } of meal.foods)
    for (const tag of tags.get(foodId)!) {
      const labels = tagFoods.get(tag) ?? [];
      if (!labels.includes(label)) tagFoods.set(tag, [...labels, label]);
    }
  const codes = activeCodes(profile);
  const names = conditions.filter((c) => codes.includes(c.code)).flatMap((c) => [c.name, ...c.aliases]);
  const context: Context = {
    profile,
    tagFoods,
    totals: meal.totals,
    targets: new Map(comparison.nutrients.map((n) => [n.code, n.target_amount])),
    healthText: fold(normalize([profile.health_context ?? '', ...names].join(' '))),
  };
  const matches: PairMatch[] = [];
  for (const rule of await listPairRules(catalog)) {
    const trace: Trace = { tagFoods: new Map(), nutrients: new Map(), profileFields: new Set() };
    if (check(rule.trigger, context, trace))
      matches.push({
        rule,
        tagFoods: trace.tagFoods,
        nutrients: [...trace.nutrients.values()],
        profileFields: [...trace.profileFields],
      });
  }
  return matches.sort((a, b) => DIRECTIONS.indexOf(a.rule.direction) - DIRECTIONS.indexOf(b.rule.direction));
}
