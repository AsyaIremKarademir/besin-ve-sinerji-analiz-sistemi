import type { ProfileInput } from '@/api/types';

import { activeCodes, type ConditionRule, type HealthCondition } from './conditions';
import { capitalize } from './format';
import { type Explanation, explanationKey, type LabelBook } from './label-store';
import { ALLERGEN_TAGS, type Certainty, type LabelEntry, parseLabel, POSSIBLE_TAGS } from './label-text';
import { ALLERGEN_LABELS } from './profile';

type Status = 'unsuitable' | 'caution' | 'ok' | 'unknown' | 'unspecified' | 'explained' | 'unreadable';
type Severity = 'high' | 'medium' | 'low' | 'good';

export type Reason = {
  kind: string;
  severity: Severity;
  message: string;
  foods: string[];
  code: string;
  source_ids: number[];
};
export type LabelFinding = {
  entry: LabelEntry;
  status: Status;
  description: string;
  reasons: Reason[];
  asked: boolean;
};
export type LabelAnalysis = {
  verdict: Status;
  findings: LabelFinding[];
  warnings: Reason[];
  favors: Reason[];
  unchecked: string[];
  source_ids: Set<number>;
};

export const STATUS_LABELS: Record<Status, string> = {
  unsuitable: 'Uygun değil',
  caution: 'Dikkat',
  ok: 'Sorun görünmüyor',
  unknown: 'Kayıtlı bilgimiz yok',
  unspecified: 'Türü yazmıyor',
  explained: 'Yapay zekâ açıkladı, doğrulanmadı',
  unreadable: 'İçindekiler listesi okunamadı',
};
export const VERDICT_TEXTS: Record<Status, string> = {
  unsuitable: 'Bu üründe profiline uymayan içerikler var.',
  caution: 'Bu üründe dikkat etmen gereken içerikler var.',
  unknown: 'Tanıdığımız içeriklerde uyarı çıkmadı, ama hakkında bilgimiz olmayan içerikler var.',
  explained: 'Bir uyarı çıkmadı, ama bazı içerikleri yapay zekâ açıkladı ve bu bilgiler doğrulanmadı.',
  unspecified: 'Bir uyarı çıkmadı, ama bazı içeriklerin hangi madde olduğu etikette yazmıyor.',
  ok: 'Kayıtlarımızda profilin için bir uyarı çıkmadı.',
  unreadable: 'Yazdıklarında tanıdığımız bir içerik bulamadık. Listeyi paketteki gibi, virgülleriyle yaz.',
};
const VERDICT_ORDER: Status[] = ['unsuitable', 'caution', 'unknown', 'explained', 'unspecified', 'ok'];
const NUTRIENT_LABELS: Record<string, string> = {
  salt_high: 'tuz',
  sugars_high: 'şeker',
  saturated_fat_high: 'doymuş yağ',
  fat_high: 'yağ',
  fiber_source: 'lif',
};
const ENZYME_DESCRIPTION =
  'Gıdadaki tepkimeleri hızlandıran protein; hamur, peynir ve meyve suyu üretiminde kullanılır.';
const SPICE_DESCRIPTION = 'Baharatların veya tat vericilerin karışımı.';
const DIET_NAMES: Record<string, string> = { vegetarian: 'vejetaryen', vegan: 'vegan', pescatarian: 'pesketaryen' };
const MEAT_TAGS = ['red_meat', 'organ_meat', 'liver', 'cured_meat'];
const MEAT_NAMES = [
  'tavuk eti',
  'hindi eti',
  'jelatin',
  'kuyruk yağı',
  'et',
  'tavuk yağı',
  'sığır bağırsağı',
  'et suyu',
  'tavuk suyu',
  'kan plazması',
  'kolajen',
  'piliç eti',
  'dana yağı',
  'domuz yağı',
];
const SEAFOOD_TAGS = ['fish', 'shellfish', 'mollusc'];
const ANIMAL_TAGS = ['milk', 'egg'];
const ANIMAL_NAMES = ['bal'];
const UNCERTAIN_ORIGIN_NAMES = [
  'peynir mayası',
  'marshmallow',
  'şekerleme',
  'mantı',
  'hyalüronik asit',
  'glukozamin',
  'kondroitin',
  'protein tozu',
];
const ADDITIVE_DIET_SOURCE = 21;
const LEVELS: Record<string, Severity> = { avoid: 'high', limit: 'medium', caution: 'low', favor: 'good', info: 'low' };
const ORDER: Record<Severity, number> = { high: 0, medium: 1, low: 2, good: 3 };

const bySeverity = (a: Reason, b: Reason) => ORDER[a.severity] - ORDER[b.severity];

function uncertainMessage(entry: LabelEntry, name: string): string {
  if (entry.kind === 'explained')
    return `Yapay zekâya göre ${name} içerebilir. Doğrulanmadı; etiketi veya üreticiyi kontrol et.`;
  if (entry.trace) return `Etikette eser miktar veya çapraz bulaşma uyarısı var: ${name}.`;
  return `Kaynağı veya içeriği kesin değil, ${name} içerebilir. Etiketi veya üreticiyi kontrol et.`;
}

function conditionReasons(entry: LabelEntry, condition: HealthCondition, names: Map<string, string>): Reason[] {
  const reason = (rule: ConditionRule, severity: Severity, message: string): Reason => ({
    kind: 'condition',
    severity,
    message: `${condition.name}: ${message}`,
    foods: [],
    code: condition.code,
    source_ids: [rule.source_id],
  });
  const rules = condition.rules.filter((r) => r.target_type === 'tag' && r.level in LEVELS);
  const covered = rules
    .flatMap((r) => r.targets)
    .filter((tag) => entry.tags[tag] === 'contains')
    .flatMap((tag) => POSSIBLE_TAGS[tag] ?? []);
  const reasons: Reason[] = [];
  for (const rule of rules) {
    const hits = rule.targets.filter((t) => t in entry.tags);
    if (hits.some((t) => entry.tags[t] === 'contains')) {
      reasons.push(reason(rule, LEVELS[rule.level], rule.message));
      continue;
    }
    const uncertain = hits.filter((t) => !covered.includes(t));
    const minor = rule.level === 'favor' || rule.level === 'info';
    if (!uncertain.length || minor || (entry.trace && rule.level !== 'avoid')) continue;
    const message = uncertainMessage(entry, uncertain.map((t) => names.get(t)!.toLowerCase()).join(' / '));
    reasons.push(reason(rule, rule.level === 'avoid' ? 'medium' : 'low', message));
  }
  return reasons;
}

function allergyReasons(entry: LabelEntry, profile: ProfileInput, sources: Map<string, number>): Reason[] {
  const reasons: Reason[] = [];
  for (const { allergen, kind } of profile.allergies) {
    let certainty: Certainty | undefined = entry.tags[allergen];
    if (allergen === 'shellfish' && !certainty && 'mollusc' in entry.tags) certainty = 'may_contain';
    if (!certainty) continue;
    const label = ALLERGEN_LABELS[allergen as keyof typeof ALLERGEN_LABELS];
    const word = kind === 'allergy' ? 'alerjin' : 'intoleransın';
    const certain = certainty === 'contains';
    const source = sources.get(allergen);
    reasons.push({
      kind: 'allergy',
      severity: certain && kind === 'allergy' ? 'high' : 'medium',
      message: certain
        ? `${capitalize(label)} içeriyor; profilinde ${label} ${word} kayıtlı.`
        : `${uncertainMessage(entry, label)} Profilinde ${label} ${word} kayıtlı.`,
      foods: [],
      code: allergen,
      source_ids: source === undefined ? [] : [source],
    });
  }
  return reasons;
}

function dietCertainty(entry: LabelEntry, diet: string): Certainty | null {
  const certainties = (tags: string[]) => tags.flatMap((t) => entry.tags[t] ?? []);
  const found = certainties(MEAT_TAGS);
  if (MEAT_NAMES.includes(entry.name)) found.push('contains');
  if (diet !== 'pescatarian') found.push(...certainties(SEAFOOD_TAGS));
  if (diet === 'vegan') {
    found.push(...certainties(ANIMAL_TAGS));
    if (ANIMAL_NAMES.includes(entry.name)) found.push('contains');
  }
  if (UNCERTAIN_ORIGIN_NAMES.includes(entry.name)) found.push('may_contain');
  const suitability = diet === 'vegan' ? entry.ingredient?.vegan : entry.ingredient?.vegetarian;
  if (suitability === 'no') found.push('contains');
  if (suitability === 'maybe') found.push('may_contain');
  if (!found.length) return null;
  return found.includes('contains') ? 'contains' : 'may_contain';
}

function dietReasons(entry: LabelEntry, diet: string): Reason[] {
  if (!(diet in DIET_NAMES) || entry.trace) return [];
  const certainty = dietCertainty(entry, diet);
  if (!certainty) return [];
  const ending =
    certainty === 'contains'
      ? 'hayvansal kaynaklı.'
      : 'hayvansal kaynaklı olabilir; kaynağı etikette yazmıyorsa üreticiye sor.';
  return [
    {
      kind: 'diet',
      severity: 'low',
      message: `Profilinde ${DIET_NAMES[diet]} beslenme seçili, bu içerik ${ending}`,
      foods: [],
      code: diet,
      source_ids: entry.ingredient?.e_code ? [ADDITIVE_DIET_SOURCE] : [],
    },
  ];
}

function describe(entry: LabelEntry, { functions, tagNames }: LabelBook): string {
  if (entry.kind === 'class') {
    const text =
      functions.get(entry.name)?.description ?? (entry.name === 'enzim' ? ENZYME_DESCRIPTION : SPICE_DESCRIPTION);
    return `${text} Etikette hangi madde olduğu yazmıyor.`;
  }
  if (entry.kind === 'unknown') {
    const text = 'Bu içerik hakkında kayıtlı bilgimiz yok.';
    return entry.suggestion ? `${text} “${entry.suggestion}” yazılmak istenmiş olabilir.` : text;
  }
  if (entry.trace) return 'Üretici bu içeriğin eser miktarda bulunabileceğini belirtiyor.';
  if (entry.declared) return 'Üretici bu içeriği alerjen olarak bildiriyor.';
  const parts: string[] = [];
  const item = entry.ingredient;
  if (item?.e_code) {
    const all = [...functions.values()];
    const roles = entry.role
      ? [entry.role]
      : item.functions.flatMap((code) => all.filter((f) => f.code === code).map((f) => f.name));
    parts.push(`${item.e_code} kodlu katkı maddesi${roles.length ? `, görevi ${roles.join(' ve ')}.` : '.'}`);
    const main = functions.get(roles[0]);
    if (main) parts.push(main.description);
    if (!item.permitted) parts.push("Türk Gıda Kodeksi'nin 2023 katkı listesinde izinli görünmüyor.");
  } else if (item?.description) parts.push(item.description);
  if (entry.inferred) parts.push('Adı tam eşleşmedi; aşağıdaki özellikler yalnızca bir olasılık.');
  const allergens = (certainty: Certainty) =>
    Object.keys(entry.tags)
      .filter((t) => ALLERGEN_TAGS.has(t) && entry.tags[t] === certainty)
      .map((t) => tagNames.get(t))
      .join(', ');
  const certain = allergens('contains');
  const maybe = allergens('may_contain');
  if (certain) parts.push(`Alerjen: ${certain}.`);
  if (maybe) parts.push(`Şunları içerebilir: ${maybe}.`);
  if (item?.note) parts.push(item.note);
  return parts.join(' ') || 'Hangisi olduğu etikette yazmıyor.';
}

function statusOf(entry: LabelEntry, reasons: Reason[]): Status {
  if (entry.kind === 'class') return 'unspecified';
  if (entry.kind === 'unknown') return 'unknown';
  if (reasons.some((r) => r.severity === 'high')) return 'unsuitable';
  if (reasons.some((r) => r.severity !== 'good')) return 'caution';
  return entry.kind === 'explained' ? 'explained' : 'ok';
}

function verdictOf(findings: LabelFinding[]): Status {
  if (findings.every((f) => f.entry.kind === 'unknown')) return 'unreadable';
  return VERDICT_ORDER.find((status) => findings.some((f) => f.status === status))!;
}

function groupReasons(findings: LabelFinding[]): Reason[] {
  const groups = new Map<string, Reason>();
  for (const { entry, reasons } of findings)
    for (const r of reasons) {
      const key = JSON.stringify([r.kind, r.severity, r.message, r.code, r.source_ids]);
      const group = groups.get(key) ?? { ...r, foods: [] };
      if (!group.foods.includes(entry.name)) group.foods.push(entry.name);
      groups.set(key, group);
    }
  return [...groups.values()].sort(bySeverity);
}

export function analyzeLabel(
  text: string,
  profile: ProfileInput,
  book: LabelBook,
  allConditions: HealthCondition[],
  explanations: Map<string, Explanation>,
): LabelAnalysis {
  const codes = activeCodes(profile);
  const conditions = allConditions.filter((c) => codes.includes(c.code));
  const findings = parseLabel(text, book.matcher).map((parsed): LabelFinding => {
    let entry = parsed;
    const explanation = entry.kind === 'unknown' ? explanations.get(explanationKey(entry.name)) : undefined;
    if (explanation?.recognized) {
      const tags = explanation.tags.filter((t) => book.tagNames.has(t)).map((t) => [t, 'may_contain'] as const);
      entry = { ...entry, kind: 'explained', tags: Object.fromEntries(tags) };
    }
    const reasons = [
      ...conditions.flatMap((c) => conditionReasons(entry, c, book.tagNames)),
      ...allergyReasons(entry, profile, book.tagSources),
      ...dietReasons(entry, profile.diet_pattern),
    ].sort(bySeverity);
    const description = explanation
      ? explanation.description || 'Bu içerik listemizde yok, yapay zekâ da tanıyamadı.'
      : describe(entry, book);
    return { entry, status: statusOf(entry, reasons), description, reasons, asked: explanation !== undefined };
  });
  const grouped = groupReasons(findings);
  const nutrients = conditions.flatMap((c) =>
    c.rules.filter((r) => r.target_type === 'nutrient').flatMap((r) => r.targets.map((t) => NUTRIENT_LABELS[t])),
  );
  return {
    verdict: verdictOf(findings),
    findings,
    warnings: grouped.filter((w) => w.severity !== 'good'),
    favors: grouped.filter((w) => w.severity === 'good'),
    unchecked: [...new Set(nutrients)],
    source_ids: new Set([
      ...grouped.flatMap((w) => w.source_ids),
      ...findings.flatMap((f) => f.entry.ingredient?.source_id ?? []),
    ]),
  };
}
