import { round } from './format';

export type EstimateKind = 'similar' | 'composed' | 'generic' | 'default';
export type FoodEstimate = {
  kind: EstimateKind;
  phrase: string;
  baseId: number;
  portionFoodId: number;
  fillings: [foodId: number, share: number][];
  ignored: string[];
  kept: string[];
  alternatives: number[];
  shareSource: string | null;
};

export const ESTIMATE_CONFIDENCE: Record<EstimateKind, number> = {
  default: 0.8,
  similar: 0.7,
  composed: 0.7,
  generic: 0.6,
};
export const DESCRIPTORS = new Set([
  'ev',
  'evde',
  'yapimi',
  'yapim',
  'yapilan',
  'yapilmis',
  'yaptigi',
  'yaptigim',
  'usulu',
  'usul',
  'annemin',
  'boy',
  'boyu',
  'orta',
  'annem',
  'anne',
  'babaannemin',
  'anneannemin',
  'taze',
  'sicak',
  'soguk',
  'sade',
  'normal',
  'klasik',
]);
const MODIFIER = /^([\p{L}\p{N}_]{2,})l[iu]$/u;
const WITHOUT = /^([\p{L}\p{N}_]{2,})s[iu]z$/u;

export const modifierRoot = (word: string) => MODIFIER.exec(word)?.[1] ?? null;
export const withoutRoot = (word: string) => WITHOUT.exec(word)?.[1] ?? null;
export const isModifier = (word: string) => MODIFIER.test(word) || WITHOUT.test(word);

export function newEstimate(
  kind: EstimateKind,
  phrase: string,
  baseId: number,
  extra: Partial<FoodEstimate> = {},
): FoodEstimate {
  return {
    kind,
    phrase,
    baseId,
    portionFoodId: baseId,
    fillings: [],
    ignored: [],
    kept: [],
    alternatives: [],
    shareSource: null,
    ...extra,
  };
}

export function estimateParts({ baseId, fillings }: FoodEstimate): [foodId: number, share: number][] {
  return [[baseId, 1 - fillings.reduce((sum, [, share]) => sum + share, 0)], ...fillings];
}

export function estimateNote(estimate: FoodEstimate, names: Map<number, string>): string {
  const { kind, phrase, ignored, kept } = estimate;
  const base = names.get(estimate.baseId);
  if (kind === 'default') {
    const others = estimate.alternatives.map((id) => names.get(id)).join(', ');
    return `'${phrase}' için türünü yazmadın; ${base} olarak hesapladım (diğer seçenekler: ${others}).`;
  }
  if (kind === 'generic') return `'${phrase}' için türünü yazmadın; ${base} değerleriyle tahmin ettim.`;
  let note = `'${phrase}' veri tabanında birebir yok; en yakın karşılık olan ${base} değerleriyle tahmin ettim.`;
  if (kind === 'composed') {
    const shares = estimateParts(estimate).map(([id, share]) => `%${round(share * 100)} ${names.get(id)}`);
    note =
      `'${phrase}' veri tabanında birebir yok; içeriğinden tahmin ettim: ${shares.join(' + ')} ` +
      `(oran ${estimate.shareSource} tarifinden).`;
  }
  if (kept.length) note += ` Bu tarifte ${kept.join(', ')} var ve çıkarılmadı; değerler bununla birlikte.`;
  if (ignored.length)
    note += ` '${ignored.join(', ')}' kısmının katkısı hesaba katılmadı; miktarıyla ayrıca yazarsan eklerim.`;
  return note;
}

export function estimateLabel(estimate: FoodEstimate | null, name: string): string {
  return estimate === null || estimate.kind === 'default' ? name : `${name} (${estimate.phrase} tahmini)`;
}
