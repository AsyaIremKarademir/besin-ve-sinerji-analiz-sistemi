import type { ProfileInput } from '@/api/types';

import type { Database } from './database';
import {
  listNutrients,
  type NutrientValue,
  nutrientsOf,
  type Reference,
  type References,
  referencesFor,
} from './food-store';
import { compact, round } from './format';
import { energySourceIds, estimateEnergy } from './profile';

export type Eaten = { foodId: number; label: string; grams: number | null };
export type EatenFood = { foodId: number; label: string; grams: number; values: Map<string, number | null> };
export type NutrientTotal = {
  code: string;
  name: string;
  unit: string;
  amount: number | null;
  status: string;
  missing: string[];
};
export type Meal = { foods: EatenFood[]; totals: Map<string, NutrientTotal>; excluded: string[]; grams: number };
export type NutrientComparison = {
  code: string;
  name: string;
  unit: string;
  amount: number | null;
  status: string;
  is_partial: boolean;
  missing_items: string[];
  target_type: string | null;
  target_amount: number | null;
  percent_of_target: number | null;
  upper_type: string | null;
  upper_amount: number | null;
  percent_of_upper: number | null;
  flags: string[];
  notes: string[];
  source_ids: number[];
};
export type MacroCode = 'protein' | 'carbohydrate' | 'fat';
export type MacroPosition = 'below' | 'within' | 'above';
export type MacroShare = {
  code: MacroCode;
  kcal: number;
  percent_of_energy: number;
  amdr_min: number | null;
  amdr_max: number | null;
  position: MacroPosition | null;
};
export type EnergyComparison = {
  kcal: number | null;
  is_partial: boolean;
  kcal_min: number;
  kcal_max: number;
  percent_of_mid: number | null;
};
export type Comparison = {
  nutrients: NutrientComparison[];
  macros: MacroShare[];
  energy: EnergyComparison;
  energySourceIds: number[];
  notes: string[];
};

const TARGET_TYPES = ['RDA', 'AI'];
const UPPER_TYPES = ['UL', 'CDRR'];
const MACRO_KCAL_PER_G: [MacroCode, number][] = [
  ['protein', 4],
  ['carbohydrate', 4],
  ['fat', 9],
];
const VEGETARIAN_IRON_FACTOR = 1.8;
const PLANT_BASED_DIETS = ['vegetarian', 'vegan'];

function totalOf(code: string, foods: Eaten[], values: Map<number, Map<string, NutrientValue>>) {
  let sum = 0;
  const statuses = new Set<string>();
  const missing: string[] = [];
  for (const { foodId, label, grams } of foods) {
    const value = values.get(foodId)?.get(code);
    if (!value || value.amount === null) {
      missing.push(label);
      continue;
    }
    sum += (value.amount * grams!) / 100;
    statuses.add(value.status);
  }
  if (!statuses.size) return { amount: null, status: 'missing', missing };
  const measured = statuses.size === 1 && statuses.has('measured');
  return { amount: round(sum, 3), status: measured ? 'measured' : 'estimated', missing };
}

export async function calculateMeal(catalog: Database, items: Eaten[]): Promise<Meal> {
  const counted = items.filter((i): i is Eaten & { grams: number } => i.grams !== null);
  const values = await nutrientsOf(
    catalog,
    counted.map((i) => i.foodId),
  );
  const nutrients = await listNutrients(catalog);
  const foods = counted.map((item) => ({
    ...item,
    values: new Map(
      nutrients.map(({ code }): [string, number | null] => {
        const amount = values.get(item.foodId)?.get(code)?.amount ?? null;
        return [code, amount === null ? null : round((amount * item.grams) / 100, 3)];
      }),
    ),
  }));
  return {
    foods,
    totals: new Map(nutrients.map((n) => [n.code, { ...n, ...totalOf(n.code, counted, values) }])),
    excluded: items.filter((i) => i.grams === null).map((i) => i.label),
    grams: round(
      foods.reduce((sum, f) => sum + f.grams, 0),
      1,
    ),
  };
}

const percentOf = (amount: number | null, reference: number | null) =>
  amount === null || !reference ? null : round((amount / reference) * 100, 1);

function scopeNote(type: string, { applies_to }: Reference): string {
  const scope = applies_to === 'supplement_only' ? 'takviye ve ilaç kaynaklı alım' : 'hazır (preformed) form';
  return `Üst sınır (${type}) yalnızca ${scope} için geçerli olduğundan besinle karşılaştırılmadı.`;
}

function compareNutrient(
  total: NutrientTotal,
  references: Map<string, Reference> | undefined,
  profile: ProfileInput,
): NutrientComparison {
  const { code, name, unit, amount, status, missing } = total;
  const notes: string[] = [];
  const sources = new Set<number>();
  let targetType = TARGET_TYPES.find((t) => references?.has(t)) ?? null;
  let target: number | null = null;
  if (targetType) {
    const reference = references!.get(targetType)!;
    target = reference.amount;
    sources.add(reference.source_id);
    if (reference.note) notes.push(reference.note);
  }
  const perKg = code === 'protein' ? references?.get('RDA_PER_KG') : undefined;
  if (perKg) {
    targetType = 'RDA_PER_KG';
    target = round(perKg.amount * profile.weight_kg, 1);
    sources.add(perKg.source_id);
    notes.push(`Protein hedefi vücut ağırlığına göre hesaplandı (${compact(perKg.amount)} g/kg).`);
  }
  if (code === 'iron' && target !== null && PLANT_BASED_DIETS.includes(profile.diet_pattern)) {
    target = round(target * VEGETARIAN_IRON_FACTOR, 1);
    notes.push('Bitkisel ağırlıklı beslenme nedeniyle demir hedefi 1,8 katına çıkarıldı.');
  }
  let upperType: string | null = null;
  let upper: number | null = null;
  for (const type of UPPER_TYPES) {
    const reference = references?.get(type);
    if (!reference) continue;
    if (reference.applies_to !== 'total_intake') {
      notes.push(scopeNote(type, reference));
      continue;
    }
    upperType = type;
    upper = reference.amount;
    sources.add(reference.source_id);
    if (reference.note && !notes.includes(reference.note)) notes.push(reference.note);
    break;
  }
  const isPartial = amount !== null && missing.length > 0;
  const percentOfUpper = percentOf(amount, upper);
  const flags: string[] = [];
  if (amount === null) flags.push('missing');
  else if (isPartial) flags.push('partial');
  if (percentOfUpper !== null && percentOfUpper > 100) flags.push(upperType === 'CDRR' ? 'above_cdrr' : 'above_ul');
  return {
    code,
    name,
    unit,
    amount,
    status,
    is_partial: isPartial,
    missing_items: missing,
    target_type: targetType,
    target_amount: target,
    percent_of_target: percentOf(amount, target),
    upper_type: upperType,
    upper_amount: upper,
    percent_of_upper: percentOfUpper,
    flags,
    notes,
    source_ids: [...sources].sort((a, b) => a - b),
  };
}

function macroShares(totals: Meal['totals'], references: References): MacroShare[] {
  const kcal = MACRO_KCAL_PER_G.map(([code, factor]) => ({ code, value: (totals.get(code)?.amount ?? NaN) * factor }));
  const energy = kcal.reduce((sum, { value }) => sum + value, 0);
  if (!(energy > 0)) return [];
  return kcal.map(({ code, value }) => {
    const share = round((value / energy) * 100, 1);
    const low = references.get(code)?.get('AMDR_MIN')?.amount ?? null;
    const high = references.get(code)?.get('AMDR_MAX')?.amount ?? null;
    const position =
      low === null || high === null ? null : share < low ? 'below' : share > high ? 'above' : ('within' as const);
    return { code, kcal: round(value, 1), percent_of_energy: share, amdr_min: low, amdr_max: high, position };
  });
}

export async function compareMeal(catalog: Database, meal: Meal, profile: ProfileInput): Promise<Comparison> {
  const references = await referencesFor(catalog, profile.sex, profile.age, profile.life_stage);
  const { kcal_min, kcal_max } = estimateEnergy(profile);
  const energy = meal.totals.get('energy')!;
  const notes = [
    'Referans değerler günlük alım içindir; tek öğün bu değerlerin bir kısmını karşılar.',
    'Değerler tahmini porsiyonlara ve gıda kompozisyon verilerine dayanır; tıbbi değerlendirme yerine geçmez.',
  ];
  if (meal.excluded.length)
    notes.push(
      `Miktarını yazmadığın için hesaba katılmayanlar: ${meal.excluded.join(', ')}. ` +
        'Miktarı eklersen sonuç yeniden hesaplanır.',
    );
  return {
    nutrients: [...meal.totals.values()]
      .filter((t) => t.code !== 'energy')
      .map((t) => compareNutrient(t, references.get(t.code), profile)),
    macros: macroShares(meal.totals, references),
    energy: {
      kcal: energy.amount,
      is_partial: energy.amount !== null && energy.missing.length > 0,
      kcal_min,
      kcal_max,
      percent_of_mid: percentOf(energy.amount, round((kcal_min + kcal_max) / 2)),
    },
    energySourceIds: energySourceIds(profile),
    notes,
  };
}

export function contributions(meal: Meal, code: string): { label: string; value: number }[] {
  return meal.foods
    .flatMap(({ label, values }) => {
      const value = values.get(code) ?? null;
      return value !== null && round(value, 2) > 0 ? [{ label, value }] : [];
    })
    .sort((a, b) => b.value - a.value);
}
