import type { ProfileInput } from '@/api/types';

import { activeCodes, type ConditionRule, type HealthCondition } from './conditions';
import type { Database } from './database';
import {
  allergensOf,
  type Certainty,
  labelTagNames,
  labelTagsOf,
  type LabelTag,
  listThresholds,
  tagsOf,
  type Threshold,
} from './food-store';
import { compact } from './format';
import type { Reason } from './label-rules';
import type { Comparison, EatenFood } from './nutrition';
import { ALLERGEN_LABELS } from './profile';

export type Checks = { warnings: Reason[]; favors: Reason[] };

const SEVERITY_ORDER = { high: 0, medium: 1, low: 2, good: 3 };
const LEVEL_SEVERITY: Record<string, Reason['severity']> = {
  avoid: 'high',
  limit: 'medium',
  caution: 'low',
  favor: 'good',
};
const DIET_NAMES: Record<string, string> = { vegetarian: 'vejetaryen', vegan: 'vegan', pescatarian: 'pesketaryen' };
const MIN_INGREDIENT_SHARE = 0.02;
const FIBER_SOURCE_GRAMS = 3;
const SALT_PER_SODIUM = 2.5 / 1000;
const MIN_PORTION_GRAMS = 100;

const unique = (labels: string[]) => [...new Set(labels)];

async function checkAllergies(catalog: Database, foods: EatenFood[], { allergies }: ProfileInput): Promise<Reason[]> {
  if (!allergies.length) return [];
  const allergens = await allergensOf(
    catalog,
    foods.map((f) => f.foodId),
  );
  const labelsWith = (allergen: string, certainty: Certainty) =>
    unique(foods.filter((f) => allergens.get(f.foodId)?.get(allergen) === certainty).map((f) => f.label));
  const sorted = [...allergies].sort((a, b) => (a.allergen < b.allergen ? -1 : 1));
  return (['contains', 'may_contain'] as const).flatMap((certainty) =>
    sorted.flatMap(({ allergen, kind }): Reason[] => {
      const labels = labelsWith(allergen, certainty);
      if (!labels.length) return [];
      const name = ALLERGEN_LABELS[allergen as keyof typeof ALLERGEN_LABELS];
      const recorded = `profilinde ${name} ${kind === 'allergy' ? 'alerjin' : 'intoleransın'} kayıtlı.`;
      const names = labels.join(', ');
      const certain = certainty === 'contains';
      return [
        {
          kind: 'allergy',
          severity: certain && kind === 'allergy' ? 'high' : 'medium',
          message: certain
            ? `${names} ${name} içeriyor; ${recorded}`
            : `${names} tarife veya ürüne göre ${name} içerebilir; ${recorded}`,
          foods: labels,
          code: allergen,
          source_ids: [],
        },
      ];
    }),
  );
}

export function conflictsWithDiet(diet: string, tags: string[], allergens: Map<string, Certainty>): boolean {
  if (diet === 'omnivore') return false;
  const contains = (...codes: string[]) => codes.some((code) => allergens.get(code) === 'contains');
  const seafood = contains('fish', 'shellfish');
  const meat = tags.includes('heme_iron') && !seafood;
  if (diet === 'pescatarian') return meat;
  return meat || seafood || (diet === 'vegan' && contains('milk', 'egg'));
}

async function checkDiet(
  catalog: Database,
  foods: EatenFood[],
  { diet_pattern: diet }: ProfileInput,
): Promise<Reason[]> {
  if (diet === 'omnivore') return [];
  const ids = foods.map((f) => f.foodId);
  const tags = await tagsOf(catalog, ids);
  const allergens = await allergensOf(catalog, ids);
  const labels = unique(
    foods.filter((f) => conflictsWithDiet(diet, tags.get(f.foodId)!, allergens.get(f.foodId)!)).map((f) => f.label),
  );
  if (!labels.length) return [];
  const message =
    `Profilinde ${DIET_NAMES[diet]} beslenme seçili, ancak ${labels.join(', ')} hayvansal kaynaklı içerik ` +
    'barındırıyor. Öğünü yanlış eşleştirdiysem düzeltebilirsin.';
  return [{ kind: 'diet', severity: 'low', message, foods: labels, code: diet, source_ids: [] }];
}

function checkUpperLimits({ nutrients }: Comparison): Reason[] {
  return nutrients
    .filter((n) => n.flags.includes('above_ul') || n.flags.includes('above_cdrr'))
    .map((n) => {
      const isUpperLevel = n.upper_type === 'UL';
      const limit = isUpperLevel
        ? 'tolere edilebilir üst alım düzeyini (UL)'
        : 'kronik hastalık riski azaltma düzeyini (CDRR)';
      return {
        kind: 'upper_limit',
        severity: isUpperLevel ? 'medium' : 'low',
        message:
          `${n.name} miktarı (${compact(n.amount!)} ${n.unit}) günlük ${limit} aşıyor ` +
          `(${compact(n.upper_amount!)} ${n.unit}, %${compact(n.percent_of_upper!)}).`,
        foods: [],
        code: n.code,
        source_ids: [],
      };
    });
}

type Amounts = Pick<EatenFood, 'values' | 'grams'>;

function isHigh(target: string, { values, grams }: Amounts, thresholds: Map<string, Threshold>): boolean {
  const code = target.replace(/_high$/, '');
  const source = target === 'fiber_source' ? 'fiber' : code === 'salt' ? 'sodium' : code;
  const value = values.get(source) ?? null;
  if (value === null || !grams) return false;
  const density = (value / grams) * 100;
  if (target === 'fiber_source') return Math.min(value, density) >= FIBER_SOURCE_GRAMS;
  const threshold = thresholds.get(code);
  if (!threshold) return false;
  const factor = code === 'salt' ? SALT_PER_SODIUM : 1;
  if (grams > MIN_PORTION_GRAMS && value * factor > threshold.portion_high_above) return true;
  return density * factor > threshold.high_above && value * factor > threshold.low_max;
}

function bestTag({ targets, level }: ConditionRule, tags: Map<string, LabelTag>): LabelTag | null {
  let best: LabelTag | null = null;
  for (const target of targets) {
    const tag = tags.get(target);
    if (!tag || (level !== 'avoid' && tag.share < MIN_INGREDIENT_SHARE)) continue;
    const stronger =
      !best || (tag.certainty === best.certainty ? tag.share > best.share : tag.certainty === 'contains');
    if (stronger) best = tag;
  }
  return best;
}

export function isRestricted(
  rules: ConditionRule[],
  amounts: Amounts,
  tags: Map<string, LabelTag>,
  thresholds: Map<string, Threshold>,
): boolean {
  return rules.some((rule) =>
    rule.target_type === 'nutrient'
      ? rule.targets.some((target) => isHigh(target, amounts, thresholds))
      : bestTag(rule, tags) !== null,
  );
}

async function checkConditions(
  catalog: Database,
  foods: EatenFood[],
  conditions: HealthCondition[],
): Promise<Reason[]> {
  if (!conditions.length) return [];
  const foodTags = await labelTagsOf(
    catalog,
    foods.map((f) => f.foodId),
  );
  const thresholds = await listThresholds(catalog);
  const tagNames = await labelTagNames(catalog);
  const found: Reason[] = [];
  for (const condition of conditions) {
    for (const rule of condition.rules) {
      if (!Object.hasOwn(LEVEL_SEVERITY, rule.level)) continue;
      const certain = new Set<string>();
      const possible = new Map<string, string>();
      for (const food of foods) {
        if (rule.target_type === 'nutrient') {
          if (rule.targets.some((t) => isHigh(t, food, thresholds))) certain.add(food.label);
          continue;
        }
        const tag = bestTag(rule, foodTags.get(food.foodId)!);
        if (tag?.certainty === 'contains') certain.add(food.label);
        else if (tag) possible.set(food.label, tagNames.get(tag.tag)!.toLowerCase());
      }
      const add = (severity: Reason['severity'], labels: string[], text: string) =>
        found.push({
          kind: 'condition',
          severity,
          message: `${condition.name} (${labels.join(', ')}): ${text}`,
          foods: labels,
          code: condition.code,
          source_ids: [rule.source_id],
        });
      if (certain.size) add(LEVEL_SEVERITY[rule.level], [...certain], rule.message);
      for (const label of certain) possible.delete(label);
      if (possible.size && rule.level !== 'favor')
        add(
          rule.level === 'avoid' ? 'medium' : 'low',
          [...possible.keys()],
          `Tarife veya ürüne göre şunu içerebilir: ${unique([...possible.values()]).join(', ')}. Etiketini kontrol et.`,
        );
    }
  }
  return found;
}

export async function runChecks(
  catalog: Database,
  foods: EatenFood[],
  profile: ProfileInput,
  conditions: HealthCondition[],
  comparison: Comparison,
): Promise<Checks> {
  const codes = activeCodes(profile);
  const found = await checkConditions(
    catalog,
    foods,
    conditions.filter((c) => codes.includes(c.code)),
  );
  const warnings = [
    ...(await checkAllergies(catalog, foods, profile)),
    ...(await checkDiet(catalog, foods, profile)),
    ...checkUpperLimits(comparison),
    ...found.filter((w) => w.severity !== 'good'),
  ];
  return {
    warnings: warnings.sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]),
    favors: found.filter((w) => w.severity === 'good'),
  };
}
