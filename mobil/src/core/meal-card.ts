import type { Macro, MealCardData, MealReply, NutrientRow, Pair } from '@/api/types';

import { amount, capitalize, join, number, percent, round } from './format';
import type { Analysis, MealSummary } from './meal-analysis';
import { inDirection, type PairMatch } from './meal-pairs';
import { isKnown } from './meal-parser';
import {
  bulletList,
  byPercent,
  EVIDENCE_LABELS,
  MACRO_LABELS,
  MEAL_TIME_LABELS,
  POSITION_LABELS,
  sectionText,
} from './meal-response';
import { contributions, type MacroShare, type Meal, type NutrientComparison } from './nutrition';

const COMPONENT_LABELS: Record<string, string> = {
  nonheme_iron: 'bitkisel demir',
  heme_iron: 'hayvansal demir',
  vitamin_c: 'C vitamini',
  vitamin_d: 'D vitamini',
  polyphenol: 'polifenol',
  phytate: 'fitat',
  oxalate: 'oksalat',
  calcium: 'kalsiyum',
  zinc: 'çinko',
  copper: 'bakır',
  curcumin: 'kurkumin',
  piperine: 'piperin',
  fat: 'yağ',
};
const LINK_LABELS: Record<string, string> = {
  supportive: 'destekler',
  reducing: 'azaltır',
  conditional: 'koşullu',
};
const DATA_LABELS: Record<string, string> = { measured: 'ölçülmüş', estimated: 'tahmini' };
const CARD_NUTRIENTS = 8;
const MAIN_SOURCE_SHARE = 0.25;
const HIDDEN_TOP_NUTRIENTS = ['sodium', 'carbohydrate', 'fat'];

const pairText = ({ rule }: PairMatch) => [rule.effect_text, rule.suggestion_text].filter(Boolean).join(' ');

export function nutrientView(n: NutrientComparison): NutrientRow {
  const isLimit = n.code === 'sodium' && n.percent_of_upper !== null;
  const share = isLimit ? n.percent_of_upper : n.percent_of_target;
  const name = isLimit ? `${n.name}, üst sınır` : n.name;
  if (n.amount === null) return { name, value: 'veri yok', percent: null, percent_text: '–', tone: '', missing: true };
  return {
    name,
    value: amount(n.amount, n.unit) + (n.is_partial ? '*' : ''),
    percent: share,
    percent_text: share === null ? '–' : percent(share),
    tone: isLimit ? 'warn' : share !== null && share >= 100 ? 'full' : '',
    missing: false,
  };
}

export const macroRows = (macros: MacroShare[]): Macro[] =>
  macros.map((m) => ({
    code: m.code,
    name: MACRO_LABELS[m.code],
    percent: m.percent_of_energy,
    position: m.position && POSITION_LABELS[m.position],
  }));

function topNutrients(nutrients: NutrientComparison[]): Pick<MealCardData, 'top' | 'partial'> {
  const top = byPercent(nutrients)
    .filter((n) => n.percent_of_target !== null && !HIDDEN_TOP_NUTRIENTS.includes(n.code))
    .slice(0, CARD_NUTRIENTS);
  return { top: top.map(nutrientView), partial: top.some((n) => n.is_partial) };
}

function pairFoods({ tagFoods }: PairMatch, component: string, meal: Meal): string[] {
  const tagged = tagFoods.get(component);
  if (tagged) return tagged;
  const found = contributions(meal, component);
  return found.filter(({ value }) => value >= found[0].value * MAIN_SOURCE_SHARE).map(({ label }) => label);
}

function pairOf(match: PairMatch, meal: Meal): Pair {
  const { rule } = match;
  const first = pairFoods(match, rule.component_a, meal);
  const second = pairFoods(match, rule.component_b, meal);
  const same = [...first].sort().join('\n') === [...second].sort().join('\n');
  const side = (foods: string[], component: string) => {
    const label = COMPONENT_LABELS[component] ?? component;
    const names = capitalize(join(foods));
    return same || !foods.length ? { main: capitalize(label), note: names } : { main: names, note: label };
  };
  return {
    direction: rule.direction,
    link: LINK_LABELS[rule.direction],
    first: side(first, rule.component_a),
    second: side(second, rule.component_b),
    text: pairText(match),
    evidence: capitalize(EVIDENCE_LABELS[rule.evidence_level]),
    source_ids: rule.source_ids,
  };
}

type SavedWarning = MealSummary['warnings'][number];

const isHint = ({ kind, severity }: SavedWarning) => kind === 'condition' && severity === 'low';
const warningText = ({ message, source_ids }: SavedWarning) =>
  capitalize(message + (source_ids.length ? ` (kaynak ${source_ids.join(', ')})` : ''));

function mealCard({ parse, meal, comparison, pairs, checks }: Analysis): MealCardData {
  const statuses = new Map(parse.items.filter(isKnown).map((i) => [i.label, i.portionStatus]));
  const { kcal, percent_of_mid } = comparison.energy;
  return {
    meal_time: MEAL_TIME_LABELS[parse.mealTime],
    food_count: meal.foods.length,
    total_g: meal.grams,
    kcal,
    percent_of_need: percent_of_mid,
    foods: meal.foods.map(({ label, grams, values }) => {
      const energy = values.get('energy') ?? null;
      return {
        name: capitalize(label),
        grams,
        estimated: statuses.get(label) === 'estimated',
        kcal: energy,
        share: energy !== null && kcal ? (energy / kcal) * 100 : null,
      };
    }),
    alerts: [
      ...checks.warnings.filter((w) => !isHint(w)).map(warningText),
      ...inDirection(pairs, 'caution').map((m) => capitalize(pairText(m))),
    ],
    hints: checks.warnings.filter(isHint).map(warningText),
    macros: macroRows(comparison.macros),
    ...topNutrients(comparison.nutrients),
    pairs: Object.keys(LINK_LABELS).flatMap((direction) =>
      inDirection(pairs, direction).map((match) => pairOf(match, meal)),
    ),
    context: [...inDirection(pairs, 'context').map(pairText), ...checks.favors.map((w) => w.message)],
  };
}

export function savedCard(summary: MealSummary, mealTime: string): MealCardData | null {
  if (!summary.items.length) return null;
  return {
    meal_time: MEAL_TIME_LABELS[mealTime],
    food_count: summary.items.length,
    total_g: summary.total_g,
    kcal: summary.energy.kcal,
    percent_of_need: summary.energy.percent_of_mid,
    foods: summary.items.map((item) => ({
      name: capitalize(item.label),
      grams: item.amount_g,
      estimated: false,
      kcal: null,
      share: null,
    })),
    alerts: summary.warnings.filter((w) => !isHint(w)).map(warningText),
    hints: summary.warnings.filter(isHint).map(warningText),
    macros: macroRows(summary.macros),
    ...topNutrients(Object.values(summary.nutrients)),
    pairs: [],
    context: [],
  };
}

function breakdown({ meal, comparison }: Analysis): MealReply['breakdown'] {
  return byPercent(comparison.nutrients.filter((n) => n.amount !== null)).map((n) => ({
    name: n.name,
    unit: n.unit,
    total: n.amount!,
    percent: n.percent_of_target,
    foods: meal.foods.map(({ label, grams, values }) => ({
      name: `${capitalize(label)} (${number(grams, 0)} g)`,
      value: values.get(n.code) ?? null,
    })),
  }));
}

function nutrientTable({ comparison }: Analysis): MealReply['nutrients'] {
  const rounded = (value: number | null, digits: number) => (value === null ? null : round(value, digits));
  return comparison.nutrients.map((n) => ({
    name: n.name,
    amount: rounded(n.amount, 2),
    unit: n.unit,
    target: rounded(n.target_amount, 2),
    percent: rounded(n.percent_of_target, 0),
    data: n.amount === null ? 'eksik' : n.is_partial ? 'kısmi' : DATA_LABELS[n.status],
  }));
}

export function ruleText({ response }: Analysis, note: string | null): string {
  const remarks = response.sections
    .filter((s) => s.key === 'clarify' || s.key === 'estimates')
    .map(({ title, lines }) => `**${title}**\n\n${bulletList(lines)}`);
  return [...(note ? [note] : []), ...remarks].join('\n\n') || 'Yazdıklarını şöyle hesapladım:';
}

export function mealReply(analysis: Analysis, text: string, saved: boolean): MealReply {
  const { sections, citations } = analysis.response;
  const notes = sections.find((s) => s.key === 'notes');
  return {
    text,
    card: mealCard(analysis),
    breakdown: breakdown(analysis),
    nutrients: nutrientTable(analysis),
    details: [
      ...(notes ? [bulletList(notes.lines)] : []),
      ...(citations.length ? [sectionText({ title: 'Kaynaklar', lines: citations })] : []),
    ].join('\n\n'),
    saved,
  };
}
