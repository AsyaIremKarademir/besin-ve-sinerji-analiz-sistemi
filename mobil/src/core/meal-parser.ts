import { type FoodIndex, type FoodMatch, isAmbiguous, isPossessive } from './food-index';
import { capitalize, compact } from './format';
import {
  DESCRIPTORS,
  estimateLabel,
  estimateNote,
  estimateParts,
  type FoodEstimate,
  modifierRoot,
} from './meal-estimate';
import {
  parseQuantity,
  type Portion,
  type PortionReason,
  type PortionStatus,
  resolvePortion,
  splitPortion,
  VAGUE_WORDS,
} from './meal-portion';
import { fold, normalize, splitSegments, turkishLower, WORD } from './normalize';

export const MEAL_TEXT_MAX_LENGTH = 1000;
const EXAMPLE_UNITS = ['porsiyon', 'kase', 'çay bardağı', 'su bardağı', 'dilim', 'adet'];
const MEAL_TIME_PREFIXES: [prefix: string, mealTime: string][] = [
  ['kahvalti', 'breakfast'],
  ['sabah', 'breakfast'],
  ['ogle', 'lunch'],
  ['aksam', 'dinner'],
  ['ara ogun', 'snack'],
  ['atistir', 'snack'],
];
const STOPWORDS = new Set([
  ...DESCRIPTORS,
  ...(
    'yedim yedik yiyorum yiyecegim ictim ictik iciyorum aldim tukettim de da ayrica sonra once bugun dun ben olarak ' +
    'kadar yaklasik civari civarinda tahminen ogun ogunde ogunu yemek yemegi yemeginde yemekte icin bir tane yaninda ' +
    'yanina ustune uzerine icine icinde'
  ).split(' '),
]);
const RANGE = new RegExp(`(?<!${WORD})(\\d{1,2})\\s*[-–]\\s*(\\d{1,2})(?!${WORD})(?![.,/]\\d)`, 'gu');
const JOINED_MODIFIERS = new RegExp(`(${WORD}+l[ıiuü]) ve (?=${WORD}+l[ıiuü](?!${WORD}))`, 'gu');
const ADD_REQUEST = `(?<!${WORD})(?:ekler(?=\\s+mi)|ekle(?!r(?!m))${WORD}*)(?:\\s+mi${WORD}*)?`;

export type ParsedItem = {
  text: string;
  foodId: number | null;
  foodName: string | null;
  candidates: { id: number; name: string }[];
  fuzzy: boolean;
  confidence: number;
  quantity: number | null;
  unit: string | null;
  grams: number | null;
  portionStatus: PortionStatus;
  portionNote: string | null;
  portionReason: PortionReason | null;
  written: string;
  knownUnits: string[];
  label: string;
  measured: boolean;
  estimate: FoodEstimate | null;
  estimateText: string | null;
  leads: boolean;
  ingredients: string[];
};
export type KnownItem = ParsedItem & { foodId: number; foodName: string };
export type MealParse = { rawText: string; mealTime: string; items: ParsedItem[]; unrecognized: string[] };

type Pending = { tokens: string[]; quantity: number | null; unit: string | null; vague: string | null };
type Draft = { match: FoodMatch; words: string[]; pending: Pending; trailing: boolean };

export const isKnown = (item: ParsedItem): item is KnownItem => item.foodId !== null;
export const asksToAdd = (text: string) => new RegExp(ADD_REQUEST, 'u').test(turkishLower(text));

const newPending = (): Pending => ({ tokens: [], quantity: null, unit: null, vague: null });
const isEmpty = (p: Pending) => p.quantity === null && p.unit === null && p.vague === null;

export function detectMealTime(text: string): string {
  const folded = fold(normalize(text));
  const words = folded.split(' ');
  const found = MEAL_TIME_PREFIXES.find(([prefix]) =>
    prefix.includes(' ') ? folded.includes(prefix) : words.some((w) => w.startsWith(prefix)),
  );
  return found?.[1] ?? 'unknown';
}

const isMealTimeWord = (word: string) =>
  MEAL_TIME_PREFIXES.some(([prefix]) => !prefix.includes(' ') && word.startsWith(prefix));

function simplify(text: string): string {
  return turkishLower(text)
    .replace(RANGE, (_, low: string, high: string) => compact((Number(low) + Number(high)) / 2))
    .replace(JOINED_MODIFIERS, '$1 ')
    .replace(new RegExp(ADD_REQUEST, 'gu'), ' ');
}

export function parseMeal(index: FoodIndex, text: string): MealParse {
  const items: ParsedItem[] = [];
  const unrecognized = new Set<string>();
  for (const segment of splitSegments(simplify(text))) {
    const { drafts, unknown } = scan(index, reorderModifiers(index, segment.split(' ')));
    for (const draft of drafts) items.push(...build(index, draft));
    for (const word of unknown) unrecognized.add(word);
  }
  return { rawText: text.trim(), mealTime: detectMealTime(text), items, unrecognized: [...unrecognized] };
}

function reorderModifiers(index: FoodIndex, tokens: string[]): string[] {
  for (const [i, token] of tokens.entries()) {
    if (!modifierRoot(fold(token)) || index.matchFood(tokens, i)) continue;
    const quantity = parseQuantity(tokens, i + 1);
    if (!quantity) continue;
    let end = i + 1 + quantity.length;
    end += index.matchUnit(tokens, end)?.length ?? 0;
    if (end < tokens.length && index.matchFood(tokens, end))
      return [...tokens.slice(0, i), ...tokens.slice(i + 1, end), token, ...tokens.slice(end)];
  }
  return tokens;
}

function findFood(index: FoodIndex, tokens: string[], i: number, hasQuantity: boolean): FoodMatch | null {
  const food = index.matchFood(tokens, i);
  if (food) return index.matchCompound(tokens, i) ?? food;
  return hasQuantity || STOPWORDS.has(fold(tokens[i])) ? null : index.matchEstimate(tokens, i);
}

function scan(index: FoodIndex, tokens: string[]): { drafts: Draft[]; unknown: string[] } {
  const drafts: Draft[] = [];
  const unknown: string[] = [];
  let pending = newPending();
  let lead: string[] = [];
  let afterQuantity = false;
  const attachToLast = () => {
    const last = drafts.at(-1);
    if (!last || !isEmpty(last.pending)) return false;
    last.pending = pending;
    last.trailing = true;
    pending = newPending();
    return true;
  };

  for (let i = 0; i < tokens.length;) {
    const word = fold(tokens[i]);
    const next = i + 1 < tokens.length ? fold(tokens[i + 1]) : '';
    if (isMealTimeWord(word) || (word === 'ara' && next.startsWith('ogun'))) {
      i += word === 'ara' ? 2 : 1;
      afterQuantity = false;
      continue;
    }
    if (word === 'bir' && (next === 'de' || next === 'da')) {
      i += 2;
      continue;
    }
    const quantity = parseQuantity(tokens, i);
    const unit = index.matchUnit(tokens, i);
    let food = findFood(index, tokens, i, quantity !== null);
    const foodLength = food?.length ?? 0;
    const unitLength = unit?.length ?? 0;
    if (quantity && pending.quantity !== null) attachToLast();
    if (quantity && quantity.length >= Math.max(foodLength, unitLength) && pending.quantity === null) {
      pending.quantity = quantity.value;
      pending.tokens.push(...tokens.slice(i, i + quantity.length));
      i += quantity.length;
      afterQuantity = true;
      continue;
    }
    if (unit && (unitLength > foodLength || (unitLength === foodLength && afterQuantity)) && pending.unit === null) {
      pending.unit = unit.unit;
      pending.tokens.push(...tokens.slice(i, i + unitLength));
      i += unitLength;
      afterQuantity = false;
      continue;
    }
    if (!food && VAGUE_WORDS.has(word)) {
      pending.vague = tokens[i];
      pending.tokens.push(tokens[i]);
      i += 1;
      continue;
    }
    if (!food && !STOPWORDS.has(word)) food = index.fuzzyFood(tokens, i);
    afterQuantity = false;
    if (!food) {
      if (!STOPWORDS.has(word)) {
        unknown.push(tokens[i]);
        if (!isEmpty(pending)) lead.push(tokens[i]);
      }
      i += 1;
      continue;
    }
    let words = tokens.slice(food.start, food.start + food.length);
    i += food.length;
    if (!food.foodIds.length) {
      unknown.push(words.join(' '));
      continue;
    }
    food = index.withDefault(food, words);
    if (lead.length && namesAKind(food, words)) {
      food = index.withUnknownWords(food, lead, words);
      unknown.splice(-lead.length);
      words = [...lead, ...words];
      if (!food.foodIds.length) {
        unknown.push(words.join(' '));
        lead = [];
        continue;
      }
    }
    drafts.push({ match: food, words, pending, trailing: false });
    pending = newPending();
    lead = [];
  }
  if (!isEmpty(pending) && !attachToLast() && !unknown.length) unknown.push(pending.tokens.join(' '));
  return { drafts, unknown };
}

function namesAKind(match: FoodMatch, words: string[]): boolean {
  if (isAmbiguous(match) || !isPossessive(words.at(-1)!)) return false;
  return match.method === 'stem' || (match.estimate !== null && !match.estimate.fillings.length);
}

function build(index: FoodIndex, { match, words, pending, trailing }: Draft): ParsedItem[] {
  const { quantity, unit, vague, tokens } = pending;
  const portionFood = match.estimate?.portionFoodId ?? (isAmbiguous(match) ? null : match.foodIds[0]);
  const portions = portionFood === null ? null : (index.portions.get(portionFood) ?? new Map<string, number>());
  const derived = portionFood === null ? new Map() : index.measures(portionFood);
  return buildItems(index, match, resolvePortion(quantity, unit, portions, vague, derived), {
    text: (trailing ? [...words, ...tokens] : [...tokens, ...words]).join(' '),
    written: words.join(' '),
    quantity,
    unit,
    knownUnits: [...(portions?.keys() ?? [])].sort(),
  });
}

export function buildItems(
  index: FoodIndex,
  match: FoodMatch,
  portion: Portion,
  source: Pick<ParsedItem, 'text' | 'written' | 'quantity' | 'unit' | 'knownUnits'>,
): ParsedItem[] {
  const { estimate } = match;
  const parts: [number | null, number][] = isAmbiguous(match)
    ? [[null, 1]]
    : estimate
      ? estimateParts(estimate)
      : [[match.foodIds[0], 1]];
  return parts.map(([foodId, share], position) => {
    const { grams, status, note, reason } = splitPortion(portion, share);
    const name = foodId === null ? null : index.names.get(foodId)!;
    return {
      ...source,
      foodId,
      foodName: name,
      candidates: (foodId === null ? match.foodIds : [foodId]).map((id) => ({ id, name: index.names.get(id)! })),
      fuzzy: foodId !== null && match.method === 'fuzzy',
      confidence: match.confidence,
      grams,
      portionStatus: status,
      portionNote: note,
      portionReason: reason,
      label: name === null ? '' : estimateLabel(estimate, name),
      measured: foodId === null || index.isMeasured(foodId),
      estimate,
      estimateText: estimate && estimateNote(estimate, index.names),
      leads: position === 0,
      ingredients: foodId === null ? [] : index.mainIngredients(foodId),
    };
  });
}

function unitsHint({ knownUnits }: ParsedItem): string {
  if (!knownUnits.length) return 'gram olarak yazabilirsin (ör. 100 g)';
  return `şu ölçülerden biriyle ya da gram olarak yazabilirsin: ${knownUnits.join(', ')}`;
}

function portionWarning(item: ParsedItem): string | null {
  const name = item.estimate?.phrase ?? item.foodName!;
  const units = item.knownUnits;
  switch (item.portionReason) {
    case 'no_amount': {
      const unit = EXAMPLE_UNITS.find((u) => units.includes(u)) ?? units[0];
      const example = unit ? `1 ${unit} ${name}` : `100 g ${name}`;
      return (
        `${capitalize(name)} için miktar yazmadın, bu yüzden hesaba katılmadı. ` +
        `Ne kadar olduğunu eklersen hesaplarım (ör. '${example}').`
      );
    }
    case 'vague':
      return (
        `'${item.text}' ifadesindeki miktar belirsiz, bu yüzden ${name} hesaba katılmadı. ` +
        `Yaklaşık miktarı ${unitsHint(item)}.`
      );
    case 'unknown_unit':
      return (
        `${capitalize(name)} için '${item.unit}' ölçüsünü grama çeviremedim, bu yüzden hesaba katılmadı. ` +
        `Miktarı ${unitsHint(item)}.`
      );
    case 'no_count_unit':
      return (
        `${capitalize(name)} için yalnızca sayı yazdın ama hangi ölçü olduğunu bilemedim, bu yüzden hesaba ` +
        `katılmadı. Miktarı ${unitsHint(item)}.`
      );
    default:
      return null;
  }
}

function itemQuestions(item: ParsedItem): string[] {
  if (item.foodId === null) {
    const names = item.candidates.map((c) => c.name).join(', ');
    return [
      `'${item.written}' birden fazla gıdaya uyuyor: ${names}. Hangisini kastettin? Netleşene kadar hesaba katılmadı.`,
    ];
  }
  const questions = item.fuzzy ? [`'${item.written}' yazdın, '${item.foodName}' olarak anladım. Doğru mu?`] : [];
  const portion = item.leads ? portionWarning(item) : null;
  return portion ? [...questions, portion] : questions;
}

export function mealQuestions({ items, unrecognized }: MealParse): string[] {
  return [
    ...items.flatMap(itemQuestions),
    ...unrecognized.map((word) => `'${word}' ifadesini tanıyamadım; hesaba katılmadı.`),
  ];
}

export function mealEstimates({ items }: MealParse): string[] {
  const notes = items
    .filter((i) => i.leads && i.grams !== null)
    .flatMap((i) => [
      ...(i.estimateText ? [i.estimateText] : []),
      ...(i.portionReason === 'derived' ? [`${capitalize(i.estimate?.phrase ?? i.foodName!)}: ${i.portionNote}`] : []),
    ]);
  return [...new Set(notes)];
}
