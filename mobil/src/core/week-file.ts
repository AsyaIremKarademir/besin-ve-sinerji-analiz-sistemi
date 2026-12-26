import { amount, capitalize, number, percent } from './format';
import { inTimeOrder, type LoggedMeal, SLOTS, totalKcal } from './meal-log';

export type ReportNutrient = {
  name: string;
  unit: string;
  total: number;
  average: number;
  target: number;
  percent: number;
  isPartial: boolean;
};
export type WeekReport = {
  owner: string;
  period: string;
  days: { name: string; key: string; date: string; meals: LoggedMeal[] }[];
  mealCount: number;
  loggedDays: number;
  kcalTotal: number;
  kcalAverage: number;
  need: { min: number; max: number };
  nutrients: ReportNutrient[];
};

const STYLE = `
@page { size: A4 landscape; margin: 14mm; }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; font: 8.5pt/11pt sans-serif; color: #000; }
h1 { margin: 0; font-size: 20pt; line-height: 24pt; color: #104752; }
h2 { margin: 10pt 0 4pt; font-size: 13pt; line-height: 16pt; color: #104752; break-after: avoid; }
p { margin: 0 0 4pt; }
.sub { font-size: 10pt; line-height: 13pt; color: #4f6a70; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th, td { padding: 4pt 6pt; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
thead th { background: #104752; color: #fff; }
tbody th, tbody td { border-bottom: 0.5pt solid #c4d6d9; }
tbody tr:nth-child(even) { background: #eaf3f4; }
.end { text-align: right; }
.meals th:first-child { width: 11%; }
.meals th:last-child { width: 9%; }
.nutrients th:first-child { width: 32%; }
.notes { margin-top: 8pt; }
`;

const escape = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');

const foodText = ({ foods, text }: LoggedMeal) =>
  foods.map(({ name, grams }) => capitalize(name) + (grams === null ? '' : ` (${number(grams, 0)} g)`)).join(', ') ||
  text;

const inSlot = (meals: LoggedMeal[], slot: string) => inTimeOrder(meals).filter((m) => m.slot === slot);

const table = (kind: string, head: string, rows: string[]) =>
  `<table class="${kind}"><thead><tr>${head}</tr></thead><tbody>${rows.join('')}</tbody></table>`;

function mealTable({ days }: WeekReport): string {
  const head = ['Gün', ...Object.values(SLOTS)].map((name) => `<th>${name}</th>`).join('');
  const rows = days.map(({ name, date, meals }) => {
    const cells = Object.keys(SLOTS).map((slot) => {
      const text = inSlot(meals, slot).map(foodText).join('; ');
      return `<td>${escape(text) || '–'}</td>`;
    });
    const kcal = meals.length ? `${number(totalKcal(meals), 0)} kcal` : '–';
    return `<tr><th>${name}<br>${date}</th>${cells.join('')}<td class="end">${kcal}</td></tr>`;
  });
  return table('meals', `${head}<th class="end">Enerji</th>`, rows);
}

function nutrientTable({ nutrients }: WeekReport): string {
  const names = ['Haftalık toplam', 'Günlük ortalama', 'Günlük hedef', 'Hedefe göre'];
  const head = `<th>Besin ögesi</th>${names.map((name) => `<th class="end">${name}</th>`).join('')}`;
  const rows = nutrients.map((n) => {
    const cells = [
      amount(n.total, n.unit) + (n.isPartial ? '*' : ''),
      amount(n.average, n.unit),
      amount(n.target, n.unit),
      percent(n.percent),
    ];
    return `<tr><th>${escape(n.name)}</th>${cells.map((cell) => `<td class="end">${cell}</td>`).join('')}</tr>`;
  });
  return table('nutrients', head, rows);
}

export function weekPage(report: WeekReport, disclaimer: string): string {
  const { owner, period, mealCount, loggedDays, kcalTotal, kcalAverage, need, nutrients } = report;
  const summary =
    `${mealCount} öğün, ${loggedDays} gün kayıt · Haftalık enerji ${number(kcalTotal, 0)} kcal · ` +
    `Günlük ortalama ${number(kcalAverage, 0)} kcal ` +
    `(günlük ihtiyaç ${number(need.min, 0)}–${number(need.max, 0)} kcal)`;
  const notes = [
    'Günlük ortalama, öğün kaydı olan günlere göre hesaplandı.',
    ...(nutrients.some((n) => n.isPartial) ? ['* Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.'] : []),
    disclaimer,
  ];
  return `<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><title>Haftalık beslenme raporu ${period}</title>
<style>${STYLE}</style></head><body>
<h1>Haftalık beslenme raporu</h1>
<p class="sub">${escape(owner)} · ${period}</p>
<p>${summary}</p>
<h2>Öğünler</h2>
${mealTable(report)}
<h2>Haftalık vitamin ve mineral alımı</h2>
${nutrientTable(report)}
<div class="notes">${notes.map((note) => `<p class="sub">${escape(note)}</p>`).join('')}</div>
</body></html>`;
}

const csvCell = (text: string) => (/[;"\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text);

export function weekCsvText({ days, nutrients }: WeekReport): string {
  const meals = days.flatMap(({ name, date, meals: eaten }) =>
    Object.entries(SLOTS).flatMap(([slot, slotName]) =>
      inSlot(eaten, slot).map((meal) => [
        name,
        date,
        slotName,
        meal.time,
        meal.text,
        foodText(meal),
        meal.kcal === null ? '' : number(meal.kcal, 0),
      ]),
    ),
  );
  const rows = [
    ['Gün', 'Tarih', 'Öğün', 'Saat', 'Yazılan', 'Besinler', 'Enerji (kcal)'],
    ...meals,
    [],
    ['Besin ögesi', 'Birim', 'Haftalık toplam', 'Günlük ortalama', 'Günlük hedef', 'Hedefe göre %'],
    ...nutrients.map((n) => [
      n.name,
      n.unit,
      number(n.total, 2),
      number(n.average, 2),
      number(n.target, 2),
      number(n.percent, 0),
    ]),
  ];
  return `\ufeff${rows.map((row) => `${row.map(csvCell).join(';')}\r\n`).join('')}`;
}
