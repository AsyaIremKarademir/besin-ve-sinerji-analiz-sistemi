import { compact, round } from './format';
import { fold } from './normalize';

export type Measures = Map<string, number>;
export type DerivedMeasures = Map<string, { grams: number; explanation: string }>;
export type PortionStatus = 'given' | 'estimated' | 'unknown';
export type PortionReason = 'vague' | 'no_amount' | 'food_unclear' | 'no_count_unit' | 'unknown_unit' | 'derived';
export type Portion = {
  grams: number | null;
  status: PortionStatus;
  note: string | null;
  reason: PortionReason | null;
};

const NUMBER_WORDS: Record<string, number> = {
  bir: 1,
  iki: 2,
  uc: 3,
  dort: 4,
  bes: 5,
  alti: 6,
  yedi: 7,
  sekiz: 8,
  dokuz: 9,
  on: 10,
  yarim: 0.5,
  ceyrek: 0.25,
};
const HALF_WORD = 'bucuk';
export const VAGUE_WORDS = new Set(['biraz', 'az', 'azicik', 'bol', 'birkac', 'cok', 'epey', 'bolca']);
export const GRAM_UNITS = new Map([
  ['g', 1],
  ['gr', 1],
  ['gram', 1],
  ['kg', 1000],
  ['kilo', 1000],
  ['kilogram', 1000],
]);
export const VOLUME_UNITS = new Map([
  ['ml', 1],
  ['mililitre', 1],
  ['cc', 1],
  ['l', 1000],
  ['lt', 1000],
  ['litre', 1000],
]);
export const UNIT_SYNONYMS: Record<string, string> = {
  tane: 'adet',
  tanesi: 'adet',
  kasik: 'yemek kaşığı',
  kasigi: 'yemek kaşığı',
  'corba kasigi': 'yemek kaşığı',
  bardagi: 'bardak',
  'ince belli': 'çay bardağı',
  'ince belli bardak': 'çay bardağı',
  canak: 'kase',
  tas: 'kase',
  kasesi: 'kase',
  tabagi: 'tabak',
  fincani: 'fincan',
  dilimi: 'dilim',
  porsiyonu: 'porsiyon',
};
const UNIT_ALIASES: Record<string, string> = {
  bardak: 'su bardağı',
  'su bardağı': 'bardak',
  kase: 'çorba kasesi',
  'çorba kasesi': 'kase',
};
const COUNT_FALLBACKS = ['adet', 'porsiyon'];
const SERVING_FALLBACKS: Record<string, string[]> = {
  tabak: ['porsiyon', 'kase'],
  kase: ['porsiyon', 'tabak'],
  porsiyon: ['tabak', 'kase'],
};
const SLICE_AS_PIECE_CATEGORIES = ['yemek', 'tatli'];
export const PIECE_UNITS = ['adet', 'dilim'];
const MIN_SERVING_PIECE_G = 30;

function parseNumber(token: string): number | null {
  if (/^\d+(?:[.,]\d+)?$/.test(token)) return Number(token.replace(',', '.'));
  const fraction = /^(\d+)\/(\d+)$/.exec(token);
  if (fraction && Number(fraction[2]) !== 0) return Number(fraction[1]) / Number(fraction[2]);
  const word = fold(token);
  return Object.hasOwn(NUMBER_WORDS, word) ? NUMBER_WORDS[word] : null;
}

export function parseQuantity(tokens: string[], start: number): { value: number; length: number } | null {
  if (start >= tokens.length) return null;
  const value = parseNumber(tokens[start]);
  if (value === null) return null;
  if (start + 1 < tokens.length) {
    if (fold(tokens[start + 1]) === HALF_WORD) return { value: value + 0.5, length: 2 };
    const following = parseNumber(tokens[start + 1]);
    if (following !== null && following < 1 && value >= 1 && Number.isInteger(value))
      return { value: value + following, length: 2 };
  }
  return value > 0 ? { value, length: 1 } : null;
}

const written = (value: number) => compact(value).replace('.', ',');

export function derivedMeasures(portions: Measures, category: string, typical: Measures): DerivedMeasures {
  const derived: DerivedMeasures = new Map();
  for (const [unit, fallbacks] of Object.entries(SERVING_FALLBACKS)) {
    const source = fallbacks.find((f) => portions.has(f));
    if (!portions.has(unit) && source)
      derived.set(unit, {
        grams: portions.get(source)!,
        explanation: `'${unit}' için ayrı bir ölçü yok; 1 ${source} miktarı kullanıldı`,
      });
  }
  if (!portions.has('adet') && portions.has('dilim') && SLICE_AS_PIECE_CATEGORIES.includes(category))
    derived.set('adet', {
      grams: portions.get('dilim')!,
      explanation: "'adet' için ayrı bir ölçü yok; 1 dilim miktarı kullanıldı",
    });
  if (!portions.has('porsiyon') && !derived.has('porsiyon')) {
    const piece = PIECE_UNITS.find((p) => (portions.get(p) ?? 0) >= MIN_SERVING_PIECE_G);
    if (piece)
      derived.set('porsiyon', {
        grams: portions.get(piece)!,
        explanation: `'porsiyon' için ayrı bir ölçü yok; 1 ${piece} miktarı kullanıldı`,
      });
  }
  for (const [unit, grams] of typical)
    if (!portions.has(unit) && !derived.has(unit))
      derived.set(unit, {
        grams,
        explanation: `'${unit}' için bu gıdaya özel ölçü yok; benzer gıdaların tipik ölçüsü kullanıldı`,
      });
  return derived;
}

const unknown = (note: string, reason: PortionReason): Portion => ({ grams: null, status: 'unknown', note, reason });

const estimated = (grams: number, note: string, reason: PortionReason | null = null): Portion => ({
  grams: round(grams, 1),
  status: 'estimated',
  note,
  reason,
});

function derivedPortion(quantity: number, unit: string, derived: DerivedMeasures): Portion {
  const { grams, explanation } = derived.get(unit)!;
  return estimated(quantity * grams, `${explanation}; 1 ${unit} ≈ ${written(grams)} g varsayımı.`, 'derived');
}

export function resolvePortion(
  quantity: number | null,
  unit: string | null,
  portions: Measures | null,
  vague: string | null,
  derived: DerivedMeasures,
): Portion {
  if (vague !== null && quantity === null)
    return unknown(`'${vague}' belirsiz bir miktar; gram tahmini yapılmadı.`, 'vague');
  if (quantity === null && unit === null) return unknown('Miktar belirtilmedi.', 'no_amount');
  const gramsPerUnit = unit === null ? undefined : GRAM_UNITS.get(fold(unit));
  if (gramsPerUnit !== undefined) {
    if (quantity === null) return unknown('Gram miktarı belirtilmedi.', 'no_amount');
    return { grams: round(quantity * gramsPerUnit, 1), status: 'given', note: null, reason: null };
  }
  const mlPerUnit = unit === null ? undefined : VOLUME_UNITS.get(fold(unit));
  if (mlPerUnit !== undefined) {
    if (quantity === null) return unknown('Hacim miktarı belirtilmedi.', 'no_amount');
    const ml = quantity * mlPerUnit;
    return estimated(ml, `${written(ml)} ml, 1 ml ≈ 1 g varsayımıyla grama çevrildi.`);
  }
  if (portions === null) return unknown('Gıda netleşmeden ölçü grama çevrilemez.', 'food_unclear');
  const count = quantity ?? 1;
  const known = [...portions.keys()].sort().join(', ') || 'yok';
  if (unit === null) {
    const direct = COUNT_FALLBACKS.find((f) => portions.has(f));
    if (direct) {
      const grams = portions.get(direct)!;
      return estimated(
        count * grams,
        `${written(count)} ${direct} olarak alındı; 1 ${direct} ≈ ${written(grams)} g varsayımı.`,
      );
    }
    const indirect = COUNT_FALLBACKS.find((f) => derived.has(f));
    if (indirect) return derivedPortion(count, indirect, derived);
    return unknown(
      `Ölçü belirtilmedi ve sayı ile kullanılabilecek bir ölçü yok; bilinen ölçüler: ${known}.`,
      'no_count_unit',
    );
  }
  const candidates = [unit, ...(UNIT_ALIASES[unit] ? [UNIT_ALIASES[unit]] : [])];
  const direct = candidates.find((c) => portions.has(c));
  if (direct) {
    const grams = portions.get(direct)!;
    const note = `1 ${direct} ≈ ${written(grams)} g varsayımı.`;
    return estimated(count * grams, direct === unit ? note : `'${unit}' ölçüsü '${direct}' olarak alındı; ${note}`);
  }
  const indirect = candidates.find((c) => derived.has(c));
  if (indirect) return derivedPortion(count, indirect, derived);
  return unknown(`'${unit}' ölçüsünün bu gıda için gram karşılığı yok; bilinen ölçüler: ${known}.`, 'unknown_unit');
}

export function splitPortion(portion: Portion, share: number): Portion {
  if (portion.grams === null || share === 1) return portion;
  return { ...portion, grams: round(portion.grams * share, 1), status: 'estimated' };
}
