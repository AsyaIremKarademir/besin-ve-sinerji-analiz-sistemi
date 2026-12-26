import { type Database, loadOnce } from './database';
import { round } from './format';
import {
  DESCRIPTORS,
  ESTIMATE_CONFIDENCE,
  type FoodEstimate,
  isModifier,
  modifierRoot,
  newEstimate,
  withoutRoot,
} from './meal-estimate';
import {
  type DerivedMeasures,
  derivedMeasures,
  GRAM_UNITS,
  type Measures,
  PIECE_UNITS,
  UNIT_SYNONYMS,
  VOLUME_UNITS,
} from './meal-portion';
import { fold, normalizeTerm } from './normalize';
import { closestMatch, similarity } from './similar';

const MAX_TERM_TOKENS = 5;
const MAX_UNIT_TOKENS = 3;
const MAX_MODIFIERS = 3;
const TYPICAL_UNITS = ['kase', 'porsiyon', 'tabak', 'yemek kaşığı', 'su bardağı', 'çay bardağı', 'kupa', 'avuç'];
const TYPICAL_MIN_FOODS = 5;
const TYPICAL_MAX_SPREAD = 2;
const NOT_A_BASE = ['su'];
const HIDDEN_INGREDIENTS = ['su', 'tuz'];
const MAIN_INGREDIENTS = 4;
const NOT_A_FILLING = ['süt', 'toz şeker', 'su', 'çiğ yumurta', 'tuz'];
const FUZZY_CUTOFF = 0.85;
const FUZZY_MIN_LENGTH = 4;
const WORD_CUTOFF = 0.8;
const CONFIDENCE = { exact: 1, folded: 0.95, stem: 0.9 };
const SUFFIXES = (
  'ndan nden indan inden undan unden lerden lardan leri lari ler lar yla yle la le nin nun ni nu yi yu si su in un i u ' +
  'den dan ten tan de da te ta ye ya e a'
)
  .split(' ')
  .sort((a, b) => b.length - a.length);

type Method = 'llm' | 'exact' | 'folded' | 'stem' | 'fuzzy' | 'unresolved' | FoodEstimate['kind'];
export type FoodMatch = {
  start: number;
  length: number;
  foodIds: number[];
  method: Method;
  confidence: number;
  estimate: FoodEstimate | null;
};
type Family = {
  id: number;
  baseId: number;
  portionId: number;
  share: number | null;
  shareSource: string | null;
  categories: Set<string>;
};
type Head = { length: number; family: Family | null; match: FoodMatch | null };
type FoodRow = { id: number; name: string; category: string; source: string };
type CatalogRows = {
  foods: FoodRow[];
  terms: { term: string; id: number }[];
  portions: { id: number; unit: string; grams: number }[];
  contents: { id: number; ingredient: number }[];
  families: Omit<Family, 'categories'>[];
  familyTerms: { id: number; term: string }[];
  familyFillings: { id: number; category: string }[];
  defaults: { term: string; id: number }[];
};

const ascending = (ids: Iterable<number>) => [...ids].sort((a, b) => a - b);
const sortedWords = (words: string[]) => [...words].sort().join(' ');
export const isAmbiguous = (match: FoodMatch) => match.estimate === null && match.foodIds.length > 1;
export const isPossessive = (word: string) => /[iu]$/.test(fold(word));

function stems(word: string): string[] {
  const found: string[] = [];
  for (const suffix of SUFFIXES) {
    if (!word.endsWith(suffix) || word.length - suffix.length < 3) continue;
    const stem = word.slice(0, -suffix.length);
    found.push(stem);
    if (stem.endsWith('g')) found.push(`${stem.slice(0, -1)}k`);
  }
  return found;
}

function entry<K, V>(map: Map<K, V>, key: K, create: () => V): V {
  let value = map.get(key);
  if (value === undefined) {
    value = create();
    map.set(key, value);
  }
  return value;
}

function median(values: number[]): number {
  const sorted = ascending(values);
  const middle = sorted.length / 2;
  return Number.isInteger(middle) ? (sorted[middle - 1] + sorted[middle]) / 2 : sorted[Math.floor(middle)];
}

export class FoodIndex {
  readonly names = new Map<number, string>();
  readonly portions = new Map<number, Measures>();
  private readonly ids = new Map<string, number>();
  private readonly calculated = new Set<number>();
  private readonly categories = new Map<number, string>();
  private readonly contents = new Map<number, number[]>();
  private readonly typical = new Map<string, Measures>();
  private readonly exact = new Map<string, Set<number>>();
  readonly folded = new Map<string, Set<number>>();
  private readonly unordered = new Map<string, Set<number>>();
  private readonly units = new Map<string, string>();
  private readonly families = new Map<string, Family>();
  private readonly defaults = new Map<string, number>();

  constructor(rows: CatalogRows) {
    for (const { id, name, category, source } of rows.foods) {
      this.names.set(id, name);
      this.ids.set(name, id);
      this.categories.set(id, category);
      if (source === 'Tarif hesaplaması' || source === 'Türetilmiş tahmin') this.calculated.add(id);
    }
    for (const { id, unit, grams } of rows.portions) entry(this.portions, id, () => new Map()).set(unit, grams);
    for (const { id, ingredient } of rows.contents) entry(this.contents, id, () => []).push(ingredient);
    this.findTypicalPortions();

    const families = new Map(rows.families.map((f) => [f.id, { ...f, categories: new Set<string>() }]));
    for (const { id, category } of rows.familyFillings) families.get(id)!.categories.add(category);
    for (const { id, term } of rows.familyTerms) this.families.set(fold(normalizeTerm(term)), families.get(id)!);
    for (const { id, term } of rows.defaults) this.defaults.set(fold(normalizeTerm(term)), id);
    for (const { term, id } of rows.terms) this.addTerm(term, id);

    for (const measures of this.portions.values())
      for (const unit of measures.keys()) this.units.set(fold(normalizeTerm(unit)), unit);
    for (const [key, unit] of Object.entries(UNIT_SYNONYMS)) if (!this.units.has(key)) this.units.set(key, unit);
    for (const key of [...GRAM_UNITS.keys(), ...VOLUME_UNITS.keys()]) this.units.set(key, key);
  }

  private addTerm(term: string, id: number) {
    const key = normalizeTerm(term);
    if (!key) return;
    const words = fold(key).split(' ');
    entry(this.exact, key, () => new Set()).add(id);
    entry(this.folded, fold(key), () => new Set()).add(id);
    if (words.length > 1) entry(this.unordered, sortedWords(words), () => new Set()).add(id);
  }

  private findTypicalPortions() {
    const found = new Map<string, Map<string, number[]>>();
    for (const [id, measures] of this.portions) {
      if (PIECE_UNITS.some((p) => measures.has(p))) continue;
      const units = entry(found, this.categories.get(id)!, () => new Map());
      for (const [unit, grams] of measures) if (TYPICAL_UNITS.includes(unit)) entry(units, unit, () => []).push(grams);
    }
    for (const [category, units] of found)
      for (const [unit, grams] of units)
        if (grams.length >= TYPICAL_MIN_FOODS && Math.max(...grams) / Math.min(...grams) <= TYPICAL_MAX_SPREAD)
          entry(this.typical, category, () => new Map()).set(unit, median(grams));
  }

  idOf(name: string): number | null {
    return this.ids.get(name) ?? null;
  }

  isMeasured(id: number): boolean {
    return !this.calculated.has(id);
  }

  measures(id: number): DerivedMeasures {
    const portions = this.portions.get(id) ?? new Map();
    const category = this.categories.get(id) ?? '';
    const hasPiece = PIECE_UNITS.some((p) => portions.has(p));
    return derivedMeasures(portions, category, (hasPiece ? undefined : this.typical.get(category)) ?? new Map());
  }

  private ingredientNames(id: number): string[] {
    return (this.contents.get(id) ?? []).map((i) => this.names.get(i)!);
  }

  mainIngredients(id: number): string[] {
    return this.ingredientNames(id)
      .filter((name) => !HIDDEN_INGREDIENTS.includes(name))
      .slice(0, MAIN_INGREDIENTS);
  }

  private ingredient(id: number, root: string): string | null {
    return this.ingredientNames(id).find((name) => fold(name).split(' ').includes(root)) ?? null;
  }

  unitNamed(written: string): string {
    return this.units.get(fold(normalizeTerm(written))) ?? written;
  }

  matchPhrase(words: string[]): FoodMatch | null {
    const useful = words.filter((word) => !DESCRIPTORS.has(fold(word)));
    const kept = useful.length ? useful : words;
    const food = this.matchFood(kept, 0);
    if (food?.length === kept.length) return this.withDefault(food, kept);
    const estimate = this.matchEstimate(kept, 0);
    return estimate?.foodIds.length && estimate.length === kept.length ? estimate : null;
  }

  matchUnit(tokens: string[], start: number): { unit: string; length: number } | null {
    for (let length = Math.min(MAX_UNIT_TOKENS, tokens.length - start); length > 0; length--) {
      const unit = this.units.get(fold(tokens.slice(start, start + length).join(' ')));
      if (unit) return { unit, length };
    }
    return null;
  }

  matchFood(tokens: string[], start: number): FoodMatch | null {
    for (let length = Math.min(MAX_TERM_TOKENS, tokens.length - start); length > 0; length--) {
      const found = this.lookup(tokens.slice(start, start + length));
      if (found)
        return {
          start,
          length,
          foodIds: ascending(found.ids),
          method: found.method,
          confidence: CONFIDENCE[found.method],
          estimate: null,
        };
    }
    return null;
  }

  private lookup(words: string[]): { ids: Set<number>; method: keyof typeof CONFIDENCE } | null {
    const phrase = words.join(' ');
    const exact = this.exact.get(phrase);
    if (exact) return { ids: exact, method: 'exact' };
    const folded = this.folded.get(fold(phrase));
    if (folded) return { ids: folded, method: 'folded' };
    const head = words.slice(0, -1).map(fold);
    for (const stem of stems(fold(words.at(-1)!))) {
      const ids = this.folded.get([...head, stem].join(' '));
      if (ids) return { ids, method: 'stem' };
    }
    return null;
  }

  fuzzyFood(tokens: string[], start: number): FoodMatch | null {
    for (const length of [2, 1]) {
      if (start + length > tokens.length) continue;
      const key = fold(tokens.slice(start, start + length).join(' '));
      if (key.length < FUZZY_MIN_LENGTH) continue;
      const close = closestMatch(key, this.folded.keys(), FUZZY_CUTOFF);
      if (close) return this.fuzzyMatch(start, length, key, close);
    }
    return null;
  }

  private fuzzyMatch(start: number, length: number, key: string, close: string): FoodMatch {
    return {
      start,
      length,
      foodIds: ascending(this.folded.get(close)!),
      method: 'fuzzy',
      confidence: round(similarity(key, close) * 0.9, 2),
      estimate: null,
    };
  }

  matchEstimate(tokens: string[], start: number): FoodMatch | null {
    const modifiers: string[] = [];
    let position = start;
    for (; position < tokens.length && modifiers.length < MAX_MODIFIERS; position++) {
      const word = fold(tokens[position]);
      if (isModifier(word)) modifiers.push(tokens[position]);
      else if (!modifiers.length || !DESCRIPTORS.has(word)) break;
    }
    if (modifiers.length) return this.modifiedDish(tokens, start, position, modifiers);
    return this.matchCompound(tokens, start) ?? this.genericDish(tokens, start);
  }

  withUnknownWords(match: FoodMatch, unknown: string[], words: string[]): FoodMatch {
    const family = this.family(words);
    if (family && family.categories.size && family.share === null) return unresolved(match.start, match.length);
    const phrase = [...unknown, ...words].join(' ');
    const base = family ? family.portionId : match.foodIds[0];
    return estimated(match.start, match.length, newEstimate('similar', phrase, base, { ignored: unknown }));
  }

  withDefault(match: FoodMatch, words: string[]): FoodMatch {
    if (!isAmbiguous(match)) return match;
    const key = fold(normalizeTerm(words.join(' ')));
    const term = [key, ...stems(key)].find((k) => this.defaults.has(k));
    const chosen = term === undefined ? undefined : this.defaults.get(term)!;
    if (chosen === undefined || !match.foodIds.includes(chosen)) return match;
    const alternatives = match.foodIds.filter((id) => id !== chosen);
    return estimated(match.start, match.length, newEstimate('default', words.join(' '), chosen, { alternatives }));
  }

  private family(words: string[]): Family | null {
    const folded = words.map(fold);
    const direct = this.families.get(folded.join(' '));
    if (direct) return direct;
    const head = folded.slice(0, -1);
    for (const stem of stems(folded.at(-1)!)) {
      const family = this.families.get([...head, stem].join(' '));
      if (family) return family;
    }
    return null;
  }

  private head(tokens: string[], start: number): Head | null {
    if (start >= tokens.length) return null;
    const match = this.matchFood(tokens, start);
    for (const length of [2, 1]) {
      if (start + length > tokens.length || (match && length < match.length)) continue;
      const family = this.family(tokens.slice(start, start + length));
      if (family) return { length, family, match: match?.length === length ? match : null };
    }
    if (match) return { length: match.length, family: null, match };
    const close = closestMatch(fold(tokens[start]), this.families.keys(), FUZZY_CUTOFF);
    if (close) return { length: 1, family: this.families.get(close)!, match: null };
    const fuzzy = this.fuzzyFood(tokens, start);
    return fuzzy && { length: fuzzy.length, family: null, match: fuzzy };
  }

  private filling(word: string, fuzzy: boolean): number | null {
    const match = fuzzy ? this.fuzzyFood([word], 0) : this.matchFood([word], 0);
    if (!match || (match.foodIds.length > 1 && !this.defaults.has(fold(word)))) return null;
    return this.withDefault(match, [word]).foodIds[0];
  }

  private modifiedDish(tokens: string[], start: number, headStart: number, modifiers: string[]): FoodMatch | null {
    const head = this.head(tokens, headStart);
    if (!head) return null;
    const { family, match } = head;
    const end = headStart + head.length;
    const headWords = tokens.slice(headStart, end);
    const words = [...modifiers, ...headWords];
    const sameDish = (ids: Set<number>) => folded(start, end - start, ascending(ids));
    const known = this.sameWords(words);
    if (known) return sameDish(known);
    for (const extra of modifiers) {
      const root = modifierRoot(fold(extra));
      const dish = root && this.sameWords([...modifiers.filter((m) => m !== extra), ...headWords]);
      if (dish && dish.size === 1 && this.ingredient([...dish][0], root)) return sameDish(dish);
    }
    const fillings = new Map<string, number | null>();
    for (const modifier of modifiers) {
      const root = modifierRoot(fold(modifier));
      fillings.set(modifier, root ? this.filling(root, false) : null);
    }
    const removes =
      match !== null &&
      modifiers.some((m) => {
        const root = withoutRoot(fold(m));
        return root !== null && this.ingredient(match.foodIds[0], root) !== null;
      });
    const hasUnknown = [...fillings.values()].includes(null);
    if ((!removes && hasUnknown) || (match === null && this.family(headWords) === null)) {
      const typo = this.closePhrase(start, end - start, words);
      if (typo) return typo;
    }
    for (const modifier of modifiers) {
      const root = modifierRoot(fold(modifier));
      if (fillings.get(modifier) === null && root) fillings.set(modifier, this.filling(root, true));
    }
    return this.estimateDish(start, end - start, words.join(' '), family, match, headWords, fillings);
  }

  matchCompound(tokens: string[], start: number): FoodMatch | null {
    const first = this.matchFood(tokens, start);
    if (!first) return null;
    const headStart = start + first.length;
    if (headStart >= tokens.length || !isPossessive(tokens[headStart]) || this.matchUnit(tokens, headStart))
      return null;
    const head = this.head(tokens, headStart);
    if (!head) return null;
    const { family, match } = head;
    if (match && match.method !== 'stem' && !family) return null;
    const end = headStart + head.length;
    const bothDrinks = [...first.foodIds, ...(match?.foodIds ?? [])].every(
      (id) => this.categories.get(id) === 'icecek',
    );
    if (match && bothDrinks) return { ...first, length: end - start };
    const nameWords = tokens.slice(start, headStart);
    return this.estimateDish(
      start,
      end - start,
      tokens.slice(start, end).join(' '),
      family,
      match,
      tokens.slice(headStart, end),
      new Map([[nameWords.join(' '), this.withDefault(first, nameWords).foodIds[0]]]),
    );
  }

  private genericDish(tokens: string[], start: number): FoodMatch | null {
    for (const length of [2, 1]) {
      if (start + length > tokens.length) continue;
      const words = tokens.slice(start, start + length);
      const family = this.family(words);
      if (family) return estimated(start, length, newEstimate('generic', words.join(' '), family.portionId));
    }
    return null;
  }

  private estimateDish(
    start: number,
    length: number,
    phrase: string,
    family: Family | null,
    match: FoodMatch | null,
    headWords: string[],
    fillings: Map<string, number | null>,
  ): FoodMatch | null {
    if (!family) {
      if (!match) return null;
      const chosen = this.withDefault(match, headWords);
      const base = chosen.foodIds[0];
      if (isAmbiguous(chosen) || NOT_A_BASE.includes(this.names.get(base)!)) return null;
      const { ignored, kept } = this.notInRecipe(base, fillings.keys());
      if (!ignored.length && !kept.length) return { ...folded(start, length, [base]), estimate: chosen.estimate };
      return estimated(start, length, newEstimate('similar', phrase, base, { ignored, kept }));
    }
    const usable = new Map<string, number>();
    for (const [name, id] of fillings)
      if (
        id !== null &&
        family.categories.has(this.categories.get(id)!) &&
        !NOT_A_FILLING.includes(this.names.get(id)!)
      )
        usable.set(name, id);
    if (family.share === null) {
      if (family.categories.size && !usable.size) return unresolved(start, length);
      const notes = this.notInRecipe(family.portionId, fillings.keys());
      return estimated(start, length, newEstimate('similar', phrase, family.portionId, notes));
    }
    const ignored = [...fillings.keys()].filter((name) => !usable.has(name));
    if (!usable.size) return estimated(start, length, newEstimate('similar', phrase, family.portionId, { ignored }));
    const shares = new Map<number, number>();
    for (const id of usable.values()) shares.set(id, (shares.get(id) ?? 0) + family.share / usable.size);
    return estimated(
      start,
      length,
      newEstimate('composed', phrase, family.baseId, {
        portionFoodId: family.portionId,
        fillings: [...shares],
        ignored,
        shareSource: family.shareSource,
      }),
    );
  }

  private notInRecipe(base: number, words: Iterable<string>): { ignored: string[]; kept: string[] } {
    const ignored: string[] = [];
    const kept: string[] = [];
    for (const word of words) {
      const key = fold(word);
      const removed = withoutRoot(key);
      const found = this.ingredient(base, removed ?? modifierRoot(key) ?? key);
      if (found === null) ignored.push(word);
      else if (removed) kept.push(found);
    }
    return { ignored, kept };
  }

  private sameWords(words: string[]): Set<number> | null {
    const keys = words.map(fold);
    const head = keys.slice(0, -1);
    const last = keys.at(-1)!;
    for (const word of [last, ...stems(last)]) {
      const found = this.unordered.get(sortedWords([...head, word]));
      if (found) return found;
    }
    return null;
  }

  private closePhrase(start: number, length: number, words: string[]): FoodMatch | null {
    const key = fold(words.join(' '));
    const phrases = [...this.folded.keys()].filter((term) => term.includes(' '));
    const close = closestMatch(key, phrases, FUZZY_CUTOFF);
    if (!close) return null;
    const ours = key.split(' ');
    const theirs = close.split(' ');
    const alike =
      ours.length === theirs.length &&
      ours.every(
        (word, i) => similarity(word, theirs[i]) >= WORD_CUTOFF && !withoutRoot(word) === !withoutRoot(theirs[i]),
      );
    return alike ? this.fuzzyMatch(start, length, key, close) : null;
  }
}

const folded = (start: number, length: number, foodIds: number[]): FoodMatch => ({
  start,
  length,
  foodIds,
  method: 'folded',
  confidence: CONFIDENCE.folded,
  estimate: null,
});

const estimated = (start: number, length: number, estimate: FoodEstimate): FoodMatch => ({
  start,
  length,
  foodIds: [estimate.baseId],
  method: estimate.kind,
  confidence: ESTIMATE_CONFIDENCE[estimate.kind],
  estimate,
});

const unresolved = (start: number, length: number): FoodMatch => ({
  start,
  length,
  foodIds: [],
  method: 'unresolved',
  confidence: 0,
  estimate: null,
});

export const foodIndex = loadOnce(async (db: Database) => {
  const all = <T>(source: string) => db.getAllAsync<T>(source, []);
  return new FoodIndex({
    foods: await all('SELECT food_id AS id, name, category, source FROM Food ORDER BY name'),
    terms: await all(
      `SELECT name AS term, food_id AS id FROM Food UNION SELECT alias AS term, food_id AS id FROM FoodAlias
       ORDER BY term, id`,
    ),
    portions: await all('SELECT food_id AS id, unit, grams FROM FoodPortion ORDER BY food_id, grams'),
    contents: await all(
      `SELECT recipe_id AS id, ingredient_id AS ingredient FROM RecipeIngredient
       ORDER BY recipe_id, grams DESC, ingredient_id`,
    ),
    families: await all(
      `SELECT family_id AS id, base_food_id AS baseId, portion_food_id AS portionId, filling_share AS share,
       share_source AS shareSource FROM FoodFamily ORDER BY family_id`,
    ),
    familyTerms: await all('SELECT family_id AS id, term FROM FoodFamilyTerm ORDER BY family_id, term'),
    familyFillings: await all('SELECT family_id AS id, category FROM FoodFamilyFilling'),
    defaults: await all('SELECT food_id AS id, term FROM FoodTermDefault'),
  });
});
