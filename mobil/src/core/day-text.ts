import type { DayData } from '@/api/types';

import { type DayAdvice, energyLeft, type Suggestion } from './day-advice';
import { amount, capitalize, join, number, percent } from './format';
import { macroRows, nutrientView } from './meal-card';

const TITLE = 'Sonraki öğünlerin için öneriler';
const HIDDEN_NUTRIENTS = ['carbohydrate', 'fat'];

const grams = (value: number) => `${number(value, 0)} g`;
const metNames = (advice: DayAdvice) => join(advice.met);

function suggestionLine(s: Suggestion): string {
  const parts = [
    `**${s.name}** (1 ${s.portion.unit}, ${grams(s.portion.grams)}): ${amount(s.amount, s.unit)}`,
    s.coversRemaining ? ', kalan ihtiyacının tamamı' : `, günlük hedefe göre ${percent(s.percent)}`,
    s.kcal === null ? '' : `, ${number(s.kcal, 0)} kcal`,
    `; yarım ${s.portion.unit} yersen ${amount(s.amount / 2, s.unit)}`,
    s.alsoCovers.length ? `; ayrıca ${join(s.alsoCovers)} katkısı var` : '',
    s.isEstimated ? ' (tahmini değer)' : '',
  ];
  return parts.join('');
}

export function dayText(advice: DayAdvice, withHealth: boolean): string {
  if (!advice.focus.length)
    return `**${TITLE}**\n- Bugün için takip edilen bütün besin ögelerinde günlük hedefine ulaştın.`;
  const lines = advice.focus.map(({ gap, foods }) => {
    const partial = gap.isPartial ? ' Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.' : '';
    const options = foods.length
      ? ` Şunlar iyi seçenek olur:${foods.map((s) => `\n    - ${suggestionLine(s)}`).join('')}`
      : ' Profiline uygun, bu açığı kapatacak bir gıda bulamadım.';
    return (
      `**${gap.name}:** bugün ${amount(gap.amount, gap.unit)} aldın, günlük hedefin ${amount(gap.target, gap.unit)} ` +
      `(${percent(gap.percent)}); ${amount(gap.remaining, gap.unit)} daha alman gerekiyor.${partial}${options}`
    );
  });
  const { energy } = advice.comparison;
  const left = energyLeft(advice);
  if (energy.kcal !== null && energy.kcal > energy.kcal_max)
    lines.push('Bugünkü enerji alımın tahmini ihtiyacını aştı; önerilerden düşük kalorili olanları seçebilirsin.');
  else if (left && advice.mealCount)
    lines.push(`Bugün için yaklaşık ${number(left.min, 0)}–${number(left.max, 0)} kcal enerji alanın kaldı.`);
  if (advice.met.length) lines.push(`**Günlük hedefi karşılanan besin ögeleri:** ${metNames(advice)}.`);
  lines.push(...advice.notes.filter((n) => withHealth || !n.aboutHealth).map((n) => n.text));
  return `**${TITLE}**\n${lines.map((line) => `- ${line}`).join('\n')}`;
}

function gaugeState(advice: DayAdvice, kcal: number): string {
  if (kcal > advice.comparison.energy.kcal_max) return 'Tahmini ihtiyacını aştın.';
  const { min } = energyLeft(advice)!;
  if (min > 0) return `İhtiyaç aralığına girmek için en az ${number(min, 0)} kcal kaldı.`;
  return 'Tahmini ihtiyaç aralığındasın.';
}

const suggestionView = (s: Suggestion): DayData['gaps'][number]['foods'][number] => ({
  name: capitalize(s.name),
  portion: `1 ${s.portion.unit}, ${grams(s.portion.grams)}${s.kcal === null ? '' : `, ${number(s.kcal, 0)} kcal`}`,
  percent: s.percent,
  gain:
    `${amount(s.amount, s.unit)}${s.isEstimated ? ' (tahmini)' : ''}, ` +
    (s.coversRemaining ? 'eksiğin tamamı' : `hedefin ${percent(s.percent)} kadarı`),
  half:
    `Yarım ${s.portion.unit} (${grams(s.portion.grams / 2)}` +
    `${s.kcal === null ? '' : `, ${number(s.kcal / 2, 0)} kcal`}): ` +
    `${amount(s.amount / 2, s.unit)}, hedefin ${percent(s.percent / 2)} kadarı`,
  also: s.alsoCovers.length ? `Ayrıca ${join(s.alsoCovers)}` : null,
});

export function dayData(advice: DayAdvice): Omit<DayData, 'log'> {
  const { energy, macros, nutrients } = advice.comparison;
  const hasMeals = advice.mealCount > 0;
  const shown = nutrients.filter(
    (n) => !HIDDEN_NUTRIENTS.includes(n.code) && (n.target_amount !== null || n.percent_of_upper !== null),
  );
  const gauge = hasMeals && energy.kcal !== null ? { kcal: energy.kcal, state: gaugeState(advice, energy.kcal) } : null;
  return {
    meal_count: advice.mealCount,
    kcal: hasMeals ? energy.kcal! : 0,
    need: { min: energy.kcal_min, max: energy.kcal_max },
    gauge,
    macros: gauge ? macroRows(macros) : [],
    nutrients: shown.map((n) =>
      hasMeals
        ? nutrientView(n)
        : { name: n.name, value: '', percent: 0, percent_text: '%0', tone: '', missing: false },
    ),
    partial: hasMeals && shown.some((n) => n.is_partial),
    gaps: advice.focus.map(({ gap, foods }) => ({
      name: gap.name,
      text:
        `${amount(gap.amount, gap.unit)} aldın, ${amount(gap.remaining, gap.unit)} eksik.` +
        (gap.isPartial ? ' Bazı gıdalarda veri eksik.' : ''),
      percent: gap.percent,
      foods: foods.map(suggestionView),
    })),
    all_met: !advice.focus.length,
    notes: [
      ...(advice.met.length ? [`Bugün hedefini karşıladığın besin ögeleri: ${metNames(advice)}.`] : []),
      ...advice.notes.map((n) => n.text),
    ],
  };
}
