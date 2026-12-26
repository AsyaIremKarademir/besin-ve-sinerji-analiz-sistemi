import type { ProfileInput } from '@/api/types';

import { activeCodes, listConditions } from './conditions';
import { type Database, loadOnce } from './database';
import { foodIndex } from './food-index';
import {
  allergensOf,
  type Certainty,
  type LabelTag,
  labelTagsOf,
  listThresholds,
  type NutrientValue,
  nutrientsOf,
  tagsOf,
} from './food-store';
import { round } from './format';
import { conflictsWithDiet, isRestricted } from './meal-checks';
import { calculateMeal, compareMeal, type Comparison, type Eaten, type NutrientComparison } from './nutrition';

export type Gap = {
  code: string;
  name: string;
  unit: string;
  amount: number;
  target: number;
  remaining: number;
  percent: number;
  isPartial: boolean;
};
type Portion = { unit: string; grams: number };
export type Suggestion = {
  name: string;
  portion: Portion;
  amount: number;
  unit: string;
  percent: number;
  coversRemaining: boolean;
  kcal: number | null;
  isEstimated: boolean;
  alsoCovers: string[];
};
export type DayAdvice = {
  mealCount: number;
  comparison: Comparison;
  focus: { gap: Gap; foods: Suggestion[] }[];
  met: string[];
  notes: { text: string; aboutHealth: boolean }[];
};
type Candidate = {
  id: number;
  name: string;
  portion: Portion;
  nutrients: Map<string, NutrientValue>;
  tags: string[];
  allergens: Map<string, Certainty>;
  labelTags: Map<string, LabelTag>;
};

const SKIPPED_NUTRIENTS = ['sodium', 'carbohydrate'];
const SKIPPED_CATEGORIES = ['baharat', 'yag', 'tatli', 'diger'];
const PORTION_PRIORITY = [
  'porsiyon',
  'kase',
  'tabak',
  'su bardağı',
  'çorba kasesi',
  'adet',
  'dilim',
  'avuç',
  'kutu',
  'fincan',
  'kupa',
  'demet',
  'yemek kaşığı',
];
const RAW_NAME = /\((?:kuru|çiğ)\)|(?: un| unu| nişastası)$/;
const RAW_NAMES = [
  'çiğ yumurta',
  'çiğ mantı',
  'irmik',
  'antep bulguru',
  'osmancık pirinç',
  'tarhana',
  'böreklik yufka',
];
const BLOCKING_LEVELS = ['avoid', 'limit', 'caution'];
const WITHHELD_NUTRIENTS: Record<string, string[]> = {
  ckd: ['protein', 'potassium'],
  pku: ['protein'],
  hemochromatosis: ['iron', 'vitamin_c'],
  warfarin: ['vitamin_k'],
  wilson: ['copper'],
};
const MIN_COVERAGE = 0.15;
const SCORE_STEP = 0.1;
const OTHER_GAP_WEIGHT = 0.25;
const KCAL_WEIGHT = 0.001;
const MAX_GAPS = 4;
const PER_GAP = 3;

const listCandidates = loadOnce(async (catalog: Database): Promise<Candidate[]> => {
  const { portions } = await foodIndex(catalog);
  const rows = await catalog.getAllAsync<{ id: number; name: string; category: string }>(
    'SELECT food_id AS id, name, category FROM Food ORDER BY name',
    [],
  );
  const foods = rows.flatMap(({ id, name, category }) => {
    const unit = PORTION_PRIORITY.find((u) => portions.get(id)?.has(u));
    if (!unit || SKIPPED_CATEGORIES.includes(category) || RAW_NAME.test(name) || RAW_NAMES.includes(name)) return [];
    return [{ id, name, portion: { unit, grams: portions.get(id)!.get(unit)! } }];
  });
  const ids = foods.map((f) => f.id);
  const nutrients = await nutrientsOf(catalog, ids);
  const tags = await tagsOf(catalog, ids);
  const allergens = await allergensOf(catalog, ids);
  const labelTags = await labelTagsOf(catalog, ids);
  return foods.map((food) => ({
    ...food,
    nutrients: nutrients.get(food.id)!,
    tags: tags.get(food.id)!,
    allergens: allergens.get(food.id)!,
    labelTags: labelTags.get(food.id)!,
  }));
});

function portionValue({ nutrients, portion }: Candidate, code: string): number | null {
  const amount = nutrients.get(code)?.amount ?? null;
  return amount === null ? null : (amount * portion.grams) / 100;
}

async function suitableFoods(catalog: Database, profile: ProfileInput): Promise<Candidate[]> {
  const codes = activeCodes(profile);
  const conditions = (await listConditions(catalog)).filter((c) => codes.includes(c.code));
  const rules = conditions.flatMap((c) => c.rules).filter((r) => BLOCKING_LEVELS.includes(r.level));
  const thresholds = await listThresholds(catalog);
  return (await listCandidates(catalog)).filter((food) => {
    if (conflictsWithDiet(profile.diet_pattern, food.tags, food.allergens)) return false;
    if (profile.allergies.some((a) => food.allergens.has(a.allergen))) return false;
    const values = new Map([...food.nutrients.keys()].map((code) => [code, portionValue(food, code)]));
    return !isRestricted(rules, { values, grams: food.portion.grams }, food.labelTags, thresholds);
  });
}

function findGaps(nutrients: NutrientComparison[]): { gaps: Gap[]; met: string[] } {
  const gaps: Gap[] = [];
  const met: string[] = [];
  for (const n of nutrients) {
    if (SKIPPED_NUTRIENTS.includes(n.code) || !n.target_amount) continue;
    const amount = n.amount ?? (n.missing_items.length ? null : 0);
    if (amount === null) continue;
    const share = (amount / n.target_amount) * 100;
    if (share >= 100) {
      met.push(n.name);
      continue;
    }
    gaps.push({
      code: n.code,
      name: n.name,
      unit: n.unit,
      amount: round(amount, 3),
      target: n.target_amount,
      remaining: round(n.target_amount - amount, 3),
      percent: round(share, 1),
      isPartial: n.is_partial,
    });
  }
  return { gaps: gaps.sort((a, b) => a.percent - b.percent), met };
}

function exceedsUpper(food: Candidate, nutrients: NutrientComparison[]): boolean {
  return nutrients.some((n) => {
    if (n.upper_amount === null) return false;
    const extra = portionValue(food, n.code);
    return !!extra && (n.amount ?? 0) + extra > n.upper_amount;
  });
}

function rate(food: Candidate, gap: Gap, gaps: Gap[]): { rank: number; suggestion: Suggestion } | null {
  const amount = portionValue(food, gap.code);
  if (!amount) return null;
  const coverage = Math.min(amount / gap.remaining, 1);
  if (coverage < MIN_COVERAGE) return null;
  const alsoCovers: string[] = [];
  let otherScore = 0;
  for (const other of gaps) {
    const extra = other.code === gap.code ? null : portionValue(food, other.code);
    if (!extra) continue;
    const share = Math.min(extra / other.remaining, 1);
    otherScore += share;
    if (share >= MIN_COVERAGE) alsoCovers.push(other.name);
  }
  const kcal = portionValue(food, 'energy');
  const score = coverage + OTHER_GAP_WEIGHT * otherScore - KCAL_WEIGHT * (kcal ?? 0);
  return {
    rank: round(score / SCORE_STEP),
    suggestion: {
      name: food.name,
      portion: food.portion,
      amount: round(amount, 3),
      unit: gap.unit,
      percent: round((amount / gap.target) * 100, 1),
      coversRemaining: amount >= gap.remaining,
      kcal: kcal === null ? null : round(kcal, 1),
      isEstimated: food.nutrients.get(gap.code)!.status === 'estimated',
      alsoCovers,
    },
  };
}

function suggestFoods(foods: Candidate[], nutrients: NutrientComparison[], gaps: Gap[]): DayAdvice['focus'] {
  let available = foods.filter((food) => !exceedsUpper(food, nutrients));
  return gaps.map((gap) => {
    const rated = available.flatMap((food) => {
      const rating = rate(food, gap, gaps);
      return rating ? [{ ...rating, food, kcal: portionValue(food, 'energy') ?? Infinity }] : [];
    });
    const chosen = rated
      .sort(
        (a, b) => b.rank - a.rank || (a.kcal === b.kcal ? 0 : a.kcal - b.kcal) || (a.food.name < b.food.name ? -1 : 1),
      )
      .slice(0, PER_GAP);
    available = available.filter((food) => !chosen.some((c) => c.food === food));
    return { gap, foods: chosen.map((c) => c.suggestion) };
  });
}

export async function adviseDay(
  catalog: Database,
  profile: ProfileInput,
  items: Eaten[],
  mealCount: number,
): Promise<DayAdvice> {
  const day = await calculateMeal(catalog, items);
  const comparison = await compareMeal(catalog, day, profile);
  const { gaps, met } = findGaps(comparison.nutrients);
  const withheld = activeCodes(profile).flatMap((code) => WITHHELD_NUTRIENTS[code] ?? []);
  const focus = gaps.filter((g) => !withheld.includes(g.code)).slice(0, MAX_GAPS);
  const notes = [
    {
      text:
        'Öneriler veri tabanındaki gıdaların bir porsiyonundaki gerçek besin değerlerine göre seçildi; ' +
        'alerji, intolerans ve beslenme biçimine uymayan gıdalar ile günlük üst sınırı aşacak seçenekler çıkarıldı.',
      aboutHealth: false,
    },
  ];
  if (activeCodes(profile).length)
    notes.push({
      text: 'Sağlık durumun için dikkat gerektiren gıdalar da önerilerden çıkarıldı.',
      aboutHealth: true,
    });
  if (withheld.length) {
    const names = [...new Set(withheld)]
      .sort()
      .flatMap((code) => comparison.nutrients.find((n) => n.code === code)?.name ?? []);
    notes.push({
      text: `${names.join(', ')} alımını sağlık durumuna göre hekimin belirlemeli; bunlar için gıda önermiyorum.`,
      aboutHealth: true,
    });
  }
  if (focus.some((g) => g.isPartial))
    notes.push({
      text: 'Bazı gıdalarda veri eksik olduğu için gerçek alımın biraz daha yüksek olabilir.',
      aboutHealth: false,
    });
  if (day.excluded.length)
    notes.push({
      text: `Miktarı bilinmediği için günlük toplama katılmayanlar: ${day.excluded.join(', ')}.`,
      aboutHealth: false,
    });
  return {
    mealCount,
    comparison,
    focus: suggestFoods(await suitableFoods(catalog, profile), comparison.nutrients, focus),
    met,
    notes,
  };
}

export function energyLeft({ comparison: { energy } }: DayAdvice): { min: number; max: number } | null {
  if (energy.kcal === null) return null;
  return { min: Math.max(energy.kcal_min - energy.kcal, 0), max: Math.max(energy.kcal_max - energy.kcal, 0) };
}
