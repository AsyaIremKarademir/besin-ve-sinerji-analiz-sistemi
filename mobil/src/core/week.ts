import type { WeekData } from '@/api/types';

import { DISCLAIMER } from './api';
import { sessionOf, unsavedMeals } from './chat-session';
import type { Database, Databases } from './database';
import { ApiError } from './errors';
import { foodIndex } from './food-index';
import { amount, localDay } from './format';
import { eatenIn, eatenInSaved, type LoggedMeal, logSaved, logUnsaved, mealSlots, totalKcal } from './meal-log';
import { mealsBetween, mealTimes } from './meal-store';
import { calculateMeal, compareMeal } from './nutrition';
import { getProfile, type StoredProfile } from './profile-store';
import { type ReportNutrient, type WeekReport, weekCsvText, weekPage } from './week-file';

const DAY_NAMES = ['Pazartesi', 'Salı', 'Çarşamba', 'Perşembe', 'Cuma', 'Cumartesi', 'Pazar'];
const SKIPPED_NUTRIENTS = ['carbohydrate', 'fat', 'sodium'];
const WEEK_DAYS = 7;

const addDays = (day: Date, count: number) => new Date(day.getFullYear(), day.getMonth(), day.getDate() + count);
const weekStart = (day: Date) => addDays(day, -((day.getDay() + 6) % WEEK_DAYS));
const dateText = (day: Date) => localDay(day).split('-').reverse().join('.');

function weekLabel(start: Date): string {
  const text = `${dateText(start)} – ${dateText(addDays(start, WEEK_DAYS - 1))}`;
  const current = weekStart(new Date());
  if (localDay(start) === localDay(current)) return `Bu hafta (${text})`;
  return localDay(start) === localDay(addDays(current, -WEEK_DAYS)) ? `Geçen hafta (${text})` : text;
}

async function weekOptions(user: Database, profileId: number): Promise<Map<string, Date>> {
  const starts = [new Date(), ...(await mealTimes(user, profileId))].map(weekStart);
  starts.sort((a, b) => b.getTime() - a.getTime());
  return new Map(starts.map((start) => [localDay(start), start]));
}

async function reportOf({ catalog, user }: Databases, profile: StoredProfile, start: Date): Promise<WeekReport> {
  const dates = DAY_NAMES.map((_, i) => addDays(start, i));
  const saved = await mealsBetween(user, profile.id, start, addDays(start, WEEK_DAYS));
  const keys = dates.map(localDay);
  const unsaved = unsavedMeals(sessionOf(profile.id).meals).filter((m) => keys.includes(localDay(m.eatenAt)));
  const logged: LoggedMeal[] = [...saved.map(logSaved), ...unsaved.map(logUnsaved)];
  const days = dates.map((date, i) => ({
    name: DAY_NAMES[i],
    key: keys[i],
    date: dateText(date),
    meals: logged.filter((m) => m.day === keys[i]),
  }));
  const loggedDays = days.filter((d) => d.meals.length).length;

  const eaten = [
    ...eatenInSaved(await foodIndex(catalog), saved),
    ...unsaved.flatMap(({ analysis }) => eatenIn(analysis)),
  ];
  const { nutrients, energy } = await compareMeal(catalog, await calculateMeal(catalog, eaten), profile);
  const kcalTotal = totalKcal(logged);
  return {
    owner: profile.display_name || `Profil #${profile.id}`,
    period: `${dateText(start)} – ${dateText(addDays(start, WEEK_DAYS - 1))}`,
    days,
    mealCount: logged.length,
    loggedDays,
    kcalTotal,
    kcalAverage: loggedDays ? kcalTotal / loggedDays : 0,
    need: { min: energy.kcal_min, max: energy.kcal_max },
    nutrients: nutrients.flatMap((n): ReportNutrient[] => {
      if (SKIPPED_NUTRIENTS.includes(n.code) || !n.target_amount) return [];
      const total = n.amount ?? 0;
      const average = loggedDays ? total / loggedDays : 0;
      return [
        {
          name: n.name,
          unit: n.unit,
          total,
          average,
          target: n.target_amount,
          percent: (average / n.target_amount) * 100,
          isPartial: n.is_partial,
        },
      ];
    }),
  };
}

async function chooseWeek(databases: Databases, profileId: number, wanted?: string) {
  const profile = await getProfile(databases.user, profileId);
  const options = await weekOptions(databases.user, profileId);
  const start = options.get(wanted ?? '') ?? weekStart(new Date());
  return { start, options, report: await reportOf(databases, profile, start) };
}

const toneOf = (percent: number) => (percent >= 100 ? 'full' : percent < 50 ? 'warn' : '');

export async function week(databases: Databases, profileId: number, wanted?: string): Promise<WeekData> {
  const { start, options, report } = await chooseWeek(databases, profileId, wanted);
  const today = localDay();
  return {
    start: localDay(start),
    is_current: report.days.some((d) => d.key === today),
    weeks: [...options].map(([key, day]) => ({ start: key, label: weekLabel(day) })),
    meal_count: report.mealCount,
    logged_days: report.loggedDays,
    kcal_total: report.kcalTotal,
    kcal_average: report.kcalAverage,
    need: report.need,
    days: report.days.map(({ name, key, date, meals }) => ({
      name,
      date: date.slice(0, 5),
      is_today: key === today,
      meal_count: meals.length,
      kcal: totalKcal(meals),
      slots: mealSlots(meals).filter((s) => s.foods.length),
    })),
    nutrients: report.nutrients.map((n) => ({
      name: n.name,
      total: amount(n.total, n.unit) + (n.isPartial ? '*' : ''),
      average: amount(n.average, n.unit),
      percent: n.percent,
      tone: toneOf(n.percent),
    })),
    partial: report.nutrients.some((n) => n.isPartial),
  };
}

async function filledReport(databases: Databases, profileId: number, wanted: string): Promise<WeekReport> {
  const { report } = await chooseWeek(databases, profileId, wanted);
  if (!report.mealCount) throw new ApiError('Bu hafta kayıtlı öğün yok.', 404);
  return report;
}

export async function weekCsv(databases: Databases, profileId: number, start: string): Promise<string> {
  return weekCsvText(await filledReport(databases, profileId, start));
}

export async function weekHtml(databases: Databases, profileId: number, start: string): Promise<string> {
  return weekPage(await filledReport(databases, profileId, start), DISCLAIMER);
}
