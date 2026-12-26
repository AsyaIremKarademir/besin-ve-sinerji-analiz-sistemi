import type { FoodIndex, FoodMatch } from './food-index';
import { compact } from './format';
import type { Analysis } from './meal-analysis';
import { newEstimate } from './meal-estimate';
import { buildItems, mealEstimates, type MealParse, mealQuestions, type ParsedItem, parseMeal } from './meal-parser';
import { GRAM_UNITS, type Measures, type Portion, resolvePortion, VAGUE_WORDS, VOLUME_UNITS } from './meal-portion';
import { MEAL_TIME_LABELS } from './meal-response';
import { fold, normalizeTerm, WORD } from './normalize';
import { closeMatches } from './similar';

export class ToolError extends Error {}

type Item = Record<string, unknown>;
type Resolved = { item: Item; foodId: unknown; match: FoodMatch | null; similarTo: string | null };
type Unresolved = { yazilan: string; gida: string; adaylar: { food_id: number; ad: string }[] };
type Amount = { quantity: number | null; unit: string | null };

const SEARCH_LIMIT = 8;
const CANDIDATE_LIMIT = 5;
const CLOSE_CUTOFF = 0.75;
const PREFIX_MIN_LENGTH = 4;
const WRITTEN_MAX_LENGTH = 200;
const STANDARD_UNITS = ['adet', 'porsiyon', 'kase', 'fincan', 'su bardağı', 'kupa', 'kutu', 'şişe'];
const STANDARD_UNIT_BY_FOOD: Record<string, string> = { çay: 'çay bardağı' };
const WEIGHT = new RegExp(
  `(?:^|[\\p{Nd}\\s])(?:${[...GRAM_UNITS.keys(), ...VOLUME_UNITS.keys()].join('|')})(?!${WORD})`,
  'u',
);

const textOf = (value: unknown) => (value ? String(value) : '').trim();
export const listOf = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const wordsOf = (text: string) => text.split(' ').filter(Boolean);

export function searchFoods(
  index: FoodIndex,
  query: string,
  limit = SEARCH_LIMIT,
): { food_id: number; ad: string; olculer: Record<string, number> }[] {
  const key = fold(normalizeTerm(query));
  if (!key) return [];
  const found = new Set<number>();
  const addFoods = (ids: Iterable<number>) => [...ids].sort((a, b) => a - b).forEach((id) => found.add(id));
  const addTerms = (matches: (term: string) => boolean) =>
    [...index.folded.keys()]
      .filter(matches)
      .sort((a, b) => a.length - b.length)
      .forEach((term) => addFoods(index.folded.get(term)!));

  const words = wordsOf(key);
  const match = index.matchFood(words, 0);
  if (match?.length === words.length) addFoods(match.foodIds);
  addTerms((term) => term.includes(key));
  for (const word of words) {
    addFoods(index.matchFood([word], 0)?.foodIds ?? []);
    if (word.length >= PREFIX_MIN_LENGTH) addTerms((term) => term.length >= PREFIX_MIN_LENGTH && word.startsWith(term));
  }
  for (const term of closeMatches(key, index.folded.keys(), CLOSE_CUTOFF, limit)) addFoods(index.folded.get(term)!);
  return [...found].slice(0, limit).map((id) => ({
    food_id: id,
    ad: index.names.get(id)!,
    olculer: Object.fromEntries(index.portions.get(id) ?? []),
  }));
}

function foodNamed(index: FoodIndex, name: string): number | null {
  const words = wordsOf(fold(normalizeTerm(name)));
  const match = index.matchFood(words, 0);
  return match?.length === words.length && match.foodIds.length === 1 ? match.foodIds[0] : null;
}

export function resolveItems(index: FoodIndex, items: unknown[]): { resolved: Resolved[]; unresolved: Unresolved[] } {
  const resolved: Resolved[] = [];
  const unresolved: Unresolved[] = [];
  for (const value of items) {
    if (typeof value !== 'object' || value === null) continue;
    const item = value as Item;
    const name = textOf(item.gida || item.yazilan);
    const known = foodNamed(index, name);
    const match = known === null ? index.matchPhrase(wordsOf(normalizeTerm(name))) : null;
    if (known !== null) resolved.push({ item, foodId: known, match: null, similarTo: null });
    else if (item.food_id !== undefined && item.food_id !== null)
      resolved.push({ item, foodId: item.food_id, match: null, similarTo: item.gida ? name : null });
    else if (match && (match.estimate || match.foodIds.length === 1))
      resolved.push({ item, foodId: match.foodIds[0], match, similarTo: null });
    else
      unresolved.push({
        yazilan: String(item.yazilan || name),
        gida: name,
        adaylar: searchFoods(index, name, CANDIDATE_LIMIT).map(({ food_id, ad }) => ({ food_id, ad })),
      });
  }
  return { resolved, unresolved };
}

function positiveNumber(value: unknown): number | null {
  if (value === undefined || value === null || value === '') return null;
  const number = Number(value);
  if (!Number.isFinite(number)) throw new ToolError(`Geçersiz sayı: ${String(value)}`);
  return number > 0 ? number : null;
}

function writtenAmount(index: FoodIndex, foodId: number, written: string): Amount {
  const items = [...written].length > WRITTEN_MAX_LENGTH ? [] : parseMeal(index, written).items;
  const { quantity = null, unit = null } = items.find((i) => i.foodId === foodId && i.grams !== null) ?? {};
  return { quantity, unit };
}

function standardUnit(name: string, portions: Measures): string | undefined {
  const preferred = STANDARD_UNIT_BY_FOOD[name];
  if (preferred && portions.has(preferred)) return preferred;
  return STANDARD_UNITS.find((unit) => portions.has(unit) && !(unit === 'su bardağı' && portions.has('yemek kaşığı')));
}

function completePortion(
  index: FoodIndex,
  foodId: number,
  written: string,
  given: Amount,
): (Amount & { portion: Portion }) | null {
  const name = index.names.get(foodId)!;
  const portions = index.portions.get(foodId) ?? new Map<string, number>();
  const nameWords = wordsOf(fold(name));
  if (given.unit !== null && !nameWords.includes(fold(given.unit))) return null;
  const isVague = (word: string) => VAGUE_WORDS.has(word) && !nameWords.includes(word);
  if (wordsOf(fold(normalizeTerm(written))).some(isVague)) return null;
  const said = writtenAmount(index, foodId, written);
  const saidUnit = said.unit === 'bardak' ? (STANDARD_UNIT_BY_FOOD[name] ?? said.unit) : said.unit;
  const quantity = given.quantity ?? said.quantity;
  if (quantity !== null) {
    const portion = resolvePortion(quantity, saidUnit, portions, null, new Map());
    if (portion.grams !== null) return { quantity, unit: saidUnit, portion };
  }
  const unit = standardUnit(name, portions);
  if (!unit) return null;
  const count = quantity ?? 1;
  const portion = resolvePortion(count, unit, portions, null, new Map());
  const note = `Ölçü belirtilmediği için ${compact(count).replace('.', ',')} ${unit} varsayıldı; ${portion.note}`;
  return { quantity: count, unit, portion: { ...portion, note } };
}

function matchOf(foodId: number, { match, similarTo }: Resolved): FoodMatch {
  if (match) return match;
  const estimate = similarTo ? newEstimate('similar', normalizeTerm(similarTo), foodId) : null;
  return { start: 0, length: 0, foodIds: [foodId], method: 'llm', confidence: estimate ? 0.7 : 1, estimate };
}

function toItems(index: FoodIndex, resolved: Resolved): ParsedItem[] {
  const { item } = resolved;
  const foodId = Math.trunc(Number(resolved.foodId));
  const name = index.names.get(foodId);
  if (name === undefined)
    throw new ToolError(
      `food_id ${String(resolved.foodId)} veri tabanında yok; önce gida_ara ile geçerli bir gıda seç`,
    );
  const match = matchOf(foodId, resolved);
  const portionFood = match.estimate?.portionFoodId ?? foodId;
  const portions = index.portions.get(portionFood) ?? new Map<string, number>();
  const written = textOf(item.yazilan || name);
  const grams = positiveNumber(item.gram);
  const rawUnit = textOf(item.olcu);
  let amount: Amount = {
    quantity: positiveNumber(item.miktar),
    unit: rawUnit ? index.unitNamed(rawUnit) : null,
  };
  let portion = resolvePortion(amount.quantity, amount.unit, portions, null, index.measures(portionFood));
  if (grams !== null && (portion.grams === null || WEIGHT.test(fold(written.toLowerCase())))) {
    amount = { quantity: grams, unit: 'g' };
    portion = resolvePortion(grams, 'g', portions, null, new Map());
  }
  if (portion.grams === null) {
    const completed = completePortion(index, portionFood, written, amount);
    if (completed) {
      amount = { quantity: completed.quantity, unit: completed.unit };
      portion = completed.portion;
    }
  }
  return buildItems(index, match, portion, {
    text: written,
    written,
    ...amount,
    knownUnits: [...portions.keys()].sort(),
  });
}

export function buildParse(
  index: FoodIndex,
  text: string,
  mealTime: unknown,
  items: Resolved[],
  unknown: unknown[],
): MealParse {
  return {
    rawText: text,
    mealTime: typeof mealTime === 'string' && Object.hasOwn(MEAL_TIME_LABELS, mealTime) ? mealTime : 'unknown',
    items: items.flatMap((item) => toItems(index, item)),
    unrecognized: [...new Set(unknown.map((word) => String(word).trim()).filter(Boolean))],
  };
}

export function analysisPayload({ parse }: Analysis, report: string, unresolved: Unresolved[]): object {
  return {
    kalemler: parse.items.map((item) => ({
      ad: item.label || item.foodName,
      yazilan: item.written,
      gram: item.grams,
      porsiyon: item.portionStatus,
      not: item.portionNote,
    })),
    netlestirilecekler: mealQuestions(parse),
    tahminler: mealEstimates(parse),
    rapor: report,
    ...(unresolved.length ? { eslesmeyenler: unresolved } : {}),
  };
}
