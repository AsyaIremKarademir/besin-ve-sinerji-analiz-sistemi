import type { MealReply } from '@/api/types';

import type { Database, Databases } from './database';
import { ApiError } from './errors';
import { foodIndex } from './food-index';
import { localDay } from './format';
import { type Analysis, analyzeMeal } from './meal-analysis';
import { mealReply } from './meal-card';
import { fillsMissingAmount, mergeMeals, repeatsWholeMeal } from './meal-merge';
import { asksToAdd, isKnown, MEAL_TEXT_MAX_LENGTH, type MealParse, parseMeal } from './meal-parser';
import { responseText } from './meal-response';
import { mealExists, resetDay, storeMeal } from './meal-store';
import { fold, normalize } from './normalize';
import { getProfile } from './profile-store';

type DayMeal = { analysis: Analysis; eatenAt: Date; mealId: number | null };

const ADDING_WORDS = ['ilave', 'unuttum', 'unutmusum'];
const sessions = new Map<number, { day: string; meals: DayMeal[] }>();

async function mealsOfDay(user: Database, profileId: number): Promise<DayMeal[]> {
  const session = sessions.get(profileId);
  if (session?.day !== localDay()) return [];
  const meals: DayMeal[] = [];
  for (const meal of session.meals) if (meal.mealId === null || (await mealExists(user, meal.mealId))) meals.push(meal);
  return meals;
}

function mealToChange(meals: DayMeal[], text: string, change: MealParse): DayMeal | null {
  const sameTime = (wanted: string) => meals.findLast((m) => m.analysis.parse.mealTime === wanted);
  const target =
    (change.mealTime === 'unknown' ? meals.at(-1) : (sameTime(change.mealTime) ?? sameTime('unknown'))) ?? null;
  if (!target) return null;
  const { parse } = target.analysis;
  const adding =
    asksToAdd(text) ||
    fold(normalize(text))
      .split(' ')
      .some((word) => ADDING_WORDS.some((start) => word.startsWith(start)));
  const continues =
    adding || fillsMissingAmount(parse, change) || repeatsWholeMeal(parse, change, mentionedFoods(change));
  return continues ? target : null;
}

const mentionedFoods = ({ items }: MealParse) => new Set(items.filter(isKnown).map((i) => i.foodId));

export async function sendMeal(
  { catalog, user }: Databases,
  profileId: number,
  raw: string,
  save: boolean,
): Promise<MealReply> {
  const text = raw.trim();
  if (!text) throw new ApiError('Önce yediklerini yaz.', 422);
  if ([...text].length > MEAL_TEXT_MAX_LENGTH)
    throw new ApiError(`Öğün metni en fazla ${MEAL_TEXT_MAX_LENGTH} karakter olabilir`, 422);
  const profile = await getProfile(user, profileId);
  const meals = await mealsOfDay(user, profileId);
  const written = parseMeal(await foodIndex(catalog), text);
  const replaced = written.items.some(isKnown) ? mealToChange(meals, text, written) : null;
  const parse = replaced ? mergeMeals(replaced.analysis.parse, written, mentionedFoods(written)) : written;
  const analysis = await analyzeMeal(catalog, parse, profile);
  const eatenAt = replaced?.eatenAt ?? new Date();
  const replacedId = replaced?.mealId ?? null;
  const saves = save || replacedId !== null;
  const mealId = saves ? await storeMeal(user, profileId, analysis, eatenAt, replacedId) : null;
  if (!analysis.meal.foods.length) return { text: responseText(analysis.response), card: null, saved: false };
  sessions.set(profileId, {
    day: localDay(),
    meals: [...meals.filter((m) => m !== replaced), { analysis, eatenAt, mealId }],
  });
  return mealReply(analysis, saves);
}

export async function clearChat({ user }: Databases, profileId: number): Promise<{ ok: true }> {
  await getProfile(user, profileId);
  await resetDay(user, profileId, localDay());
  sessions.delete(profileId);
  return { ok: true };
}

export function forgetMeals(profileId: number): void {
  sessions.delete(profileId);
}
