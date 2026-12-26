import type { MealCardData, MealReply, NutrientRow, Pair } from '@/api/types';

import { amount, capitalize, join, number, percent, round } from './format';
import type { Reason } from './label-rules';
import type { Analysis } from './meal-analysis';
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
import { contributions, type Meal, type NutrientComparison } from './nutrition';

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

const ruleText = ({ rule }: PairMatch) => [rule.effect_text, rule.suggestion_text].filter(Boolean).join(' ');

function nutrientView(n: NutrientComparison): NutrientRow {
  const share = n.percent_of_target!;
  return {
    name: n.name,
    value: amount(n.amount!, n.unit) + (n.is_partial ? '*' : ''),
    percent: share,
    percent_text: percent(share),
    tone: share >= 100 ? 'full' : '',
    missing: false,
  };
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
    text: ruleText(match),
    evidence: capitalize(EVIDENCE_LABELS[rule.evidence_level]),
    source_ids: rule.source_ids,
  };
}

const isHint = ({ kind, severity }: Reason) => kind === 'condition' && severity === 'low';
const warningText = ({ message, source_ids }: Reason) =>
  capitalize(message + (source_ids.length ? ` (kaynak ${source_ids.join(', ')})` : ''));

function mealCard({ parse, meal, comparison, pairs, checks }: Analysis): MealCardData {
  const statuses = new Map(parse.items.filter(isKnown).map((i) => [i.label, i.portionStatus]));
  const { kcal, percent_of_mid } = comparison.energy;
  const top = byPercent(comparison.nutrients)
    .filter((n) => n.percent_of_target !== null && !HIDDEN_TOP_NUTRIENTS.includes(n.code))
    .slice(0, CARD_NUTRIENTS);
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
      ...inDirection(pairs, 'caution').map((m) => capitalize(ruleText(m))),
    ],
    hints: checks.warnings.filter(isHint).map(warningText),
    macros: comparison.macros.map((m) => ({
      code: m.code,
      name: MACRO_LABELS[m.code],
      percent: m.percent_of_energy,
      position: m.position && POSITION_LABELS[m.position],
    })),
    top: top.map(nutrientView),
    partial: top.some((n) => n.is_partial),
    pairs: Object.keys(LINK_LABELS).flatMap((direction) =>
      inDirection(pairs, direction).map((match) => pairOf(match, meal)),
    ),
    context: [...inDirection(pairs, 'context').map(ruleText), ...checks.favors.map((w) => w.message)],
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

export function mealReply(analysis: Analysis, saved: boolean): MealReply {
  const { sections, citations } = analysis.response;
  const notes = sections.find((s) => s.key === 'notes');
  const remarks = sections
    .filter((s) => s.key === 'clarify' || s.key === 'estimates')
    .map(({ title, lines }) => `**${title}**\n\n${bulletList(lines)}`);
  return {
    text: remarks.join('\n\n') || 'Yazdıklarını şöyle hesapladım:',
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
