import type { Database } from './database';
import { amount, capitalize, join, number, percent } from './format';
import type { Reason } from './label-rules';
import { citation, listSources } from './label-store';
import type { Checks } from './meal-checks';
import { inDirection, matchedFoods, type PairMatch } from './meal-pairs';
import { isKnown, mealEstimates, type MealParse, mealQuestions } from './meal-parser';
import {
  type Comparison,
  contributions,
  type MacroCode,
  type MacroPosition,
  type Meal,
  type NutrientComparison,
} from './nutrition';

export type SectionKey =
  'alerts' | 'clarify' | 'summary' | 'nutrients' | 'estimates' | 'reducing' | 'supportive' | 'context' | 'notes';
export type Section = { key: SectionKey; title: string; lines: string[] };
export type Response = { intro: string; sections: Section[]; citations: string[] };

export const EVIDENCE_LABELS: Record<string, string> = {
  well_supported: 'güçlü kanıt',
  conditional: 'koşullu kanıt',
  limited: 'sınırlı kanıt',
};
export const MACRO_LABELS: Record<MacroCode, string> = {
  protein: 'Protein',
  carbohydrate: 'Karbonhidrat',
  fat: 'Yağ',
};
export const POSITION_LABELS: Record<MacroPosition, string> = {
  below: 'önerilen aralığın altında',
  within: 'önerilen aralıkta',
  above: 'önerilen aralığın üstünde',
};
export const MEAL_TIME_LABELS: Record<string, string> = {
  breakfast: 'Kahvaltı',
  lunch: 'Öğle yemeği',
  dinner: 'Akşam yemeği',
  snack: 'Ara öğün',
  unknown: 'Öğün',
};
const SEVERITY_MARKS = { high: 'Önemli', medium: 'Dikkat', low: 'Bilgi', good: 'İyi' };
const GOOD_SOURCE_PERCENT = 20;
const EXCLUDED_NOTE_PREFIX = 'Miktarını yazmadığın için';
const ENERGY_SOURCE_IDS = [3, 16];

const ascending = (ids: Iterable<number>) => [...new Set(ids)].sort((a, b) => a - b);
const cite = (ids: number[]) => (ids.length ? ` [${ascending(ids).join(', ')}]` : '');
const reasonLine = (reason: Reason) => `${reason.message}${cite(reason.source_ids)}`;

export const byPercent = (nutrients: NutrientComparison[]) =>
  [...nutrients].sort(
    (a, b) =>
      Number(a.percent_of_target === null) - Number(b.percent_of_target === null) ||
      (b.percent_of_target ?? 0) - (a.percent_of_target ?? 0),
  );

export const bulletList = (lines: string[]) => lines.map((line) => `- ${line}`).join('\n');

function introText(meal: Meal, parse: MealParse): string {
  if (!meal.foods.length) return 'Yazdığın öğünde miktarıyla birlikte hesaplayabileceğim bir gıda bulamadım.';
  const statuses = new Map(parse.items.filter(isKnown).map((i) => [i.label, i.portionStatus]));
  const described = meal.foods.map(({ label, grams }) => {
    const source = statuses.get(label) === 'estimated' ? 'standart porsiyon tahmini' : 'yazdığın miktar';
    return `${label} (${number(grams, 0)} g, ${source})`;
  });
  const when = MEAL_TIME_LABELS[parse.mealTime];
  return `${when} için şunları hesapladım: ${join(described)}. Toplam ${number(meal.grams, 0)} g.`;
}

function estimateLines(parse: MealParse): string[] {
  const counted = parse.items.filter(isKnown).filter((i) => i.grams !== null);
  const lines = mealEstimates(parse).map(capitalize);
  const recipes = new Set(
    counted
      .filter((i) => !i.measured)
      .map((i) => (i.ingredients.length ? `${i.foodName} (${i.ingredients.join(', ')} dahil)` : i.foodName)),
  );
  const measured = new Set(counted.filter((i) => i.measured).map((i) => i.foodName));
  if (recipes.size)
    lines.push(`Besin değeri ölçüm değil, tarif ya da içerik hesabına dayanan tahmin: ${join([...recipes])}.`);
  if (lines.length && measured.size)
    lines.push(`Besin değeri ölçülmüş kaynak verisi (USDA/TürKomp): ${join([...measured])}.`);
  return lines;
}

function summaryLines({ energy, macros, nutrients }: Comparison): string[] {
  const lines: string[] = [];
  if (energy.kcal !== null)
    lines.push(
      `Enerji: ${amount(energy.kcal, 'kcal')}; günlük tahmini ihtiyacın ` +
        `${number(energy.kcal_min, 0)}–${number(energy.kcal_max, 0)} kcal, bu öğün orta noktaya göre ` +
        `${percent(energy.percent_of_mid!)}.` +
        (energy.is_partial ? ' Bazı gıdalarda enerji verisi eksik olduğundan gerçek değer daha yüksek olabilir.' : '') +
        cite(ENERGY_SOURCE_IDS),
    );
  const good = nutrients.filter((n) => n.code !== 'sodium' && (n.percent_of_target ?? 0) >= GOOD_SOURCE_PERCENT);
  if (good.length)
    lines.push(
      `Günlük hedefe göre ${percent(GOOD_SOURCE_PERCENT)} ve üzeri katkı sağlanan besin ögeleri: ` +
        `${join(good.map((n) => n.name))}.`,
    );
  for (const m of macros) {
    const range =
      m.position === null ? '' : ` (${POSITION_LABELS[m.position]}: ${percent(m.amdr_min!)}–${percent(m.amdr_max!)})`;
    lines.push(`${MACRO_LABELS[m.code]}: enerjideki payı ${percent(m.percent_of_energy)}${range}`);
  }
  return lines;
}

function nutrientLines({ nutrients }: Comparison, meal: Meal): string[] {
  const lines = byPercent(nutrients.filter((n) => n.amount !== null)).map((n) => {
    let line = `${n.name}: ${amount(n.amount!, n.unit)}`;
    if (n.percent_of_target !== null) line += ` (günlük hedefe göre ${percent(n.percent_of_target)})`;
    const sources = contributions(meal, n.code).map(({ label, value }) => `${label} ${amount(value, n.unit)}`);
    if (sources.length) line += ` — kaynakları: ${sources.join(', ')}`;
    if (n.is_partial) line += `; ${join(n.missing_items)} için veri yok, gerçek değer daha yüksek olabilir`;
    return line;
  });
  const missing = nutrients.filter((n) => n.amount === null).map((n) => n.name);
  if (lines.length && missing.length) lines.push(`Veri bulunmayan besin ögeleri: ${join(missing)}.`);
  return lines;
}

function pairLine(match: PairMatch): string {
  const { rule, nutrients } = match;
  const foods = matchedFoods(match);
  const trigger = [
    ...(foods.length ? [join(foods)] : []),
    ...nutrients.map((n) => `${n.name}: ${amount(n.amount, n.unit)}`),
  ];
  const parts = [
    `${rule.type_label}${trigger.length ? ` (${trigger.join('; ')})` : ''}: ${rule.effect_text}`,
    rule.suggestion_text && `Öneri: ${rule.suggestion_text}`,
    rule.limitation_text && `Sınırlılık: ${rule.limitation_text}`,
    `(${capitalize(EVIDENCE_LABELS[rule.evidence_level])}, ${rule.id})${cite(rule.source_ids)}`,
  ];
  return parts.filter(Boolean).join(' ');
}

export async function buildResponse(
  catalog: Database,
  parse: MealParse,
  meal: Meal,
  comparison: Comparison,
  pairs: PairMatch[],
  { warnings, favors }: Checks,
): Promise<Response> {
  const hasFood = meal.foods.length > 0;
  const lines = (direction: string) => inDirection(pairs, direction).map(pairLine);
  const questions = mealQuestions(parse);
  const alerts = warnings.map((w) => `${SEVERITY_MARKS[w.severity]}: ${reasonLine(w)}`);
  const all: Section[] = [
    { key: 'alerts', title: 'Dikkat edilmesi gerekenler', lines: hasFood ? [...alerts, ...lines('caution')] : alerts },
    { key: 'clarify', title: 'Netleştirmem gerekenler', lines: questions },
  ];
  if (hasFood)
    all.push(
      { key: 'summary', title: 'Besin özeti', lines: summaryLines(comparison) },
      { key: 'nutrients', title: 'Besin ögeleri', lines: nutrientLines(comparison, meal) },
      { key: 'estimates', title: 'Tahmini hesapladıklarım', lines: estimateLines(parse) },
      {
        key: 'reducing',
        title: 'Emilimi azaltabilecek birliktelikler',
        lines: [...lines('reducing'), ...lines('conditional')],
      },
      { key: 'supportive', title: 'Destekleyici birliktelikler', lines: lines('supportive') },
      { key: 'context', title: 'Profiline özel notlar', lines: [...lines('context'), ...favors.map(reasonLine)] },
      {
        key: 'notes',
        title: 'Notlar',
        lines: comparison.notes.filter((note) => !questions.length || !note.startsWith(EXCLUDED_NOTE_PREFIX)),
      },
    );
  const used = new Set([
    ...ENERGY_SOURCE_IDS,
    ...comparison.nutrients.filter((n) => n.amount !== null).flatMap((n) => n.source_ids),
    ...[...warnings, ...favors].flatMap((w) => w.source_ids),
    ...pairs.flatMap((m) => m.rule.source_ids),
  ]);
  return {
    intro: introText(meal, parse),
    sections: all.filter((s) => s.lines.length),
    citations: hasFood ? (await listSources(catalog)).filter((s) => used.has(s.id)).map(citation) : [],
  };
}

export const sectionText = ({ title, lines }: Pick<Section, 'title' | 'lines'>) => `**${title}**\n${bulletList(lines)}`;

export function responseText({ intro, sections, citations }: Response): string {
  const parts = [intro, ...sections.map(sectionText)];
  if (citations.length) parts.push(sectionText({ title: 'Kaynaklar', lines: citations }));
  return parts.join('\n\n');
}
