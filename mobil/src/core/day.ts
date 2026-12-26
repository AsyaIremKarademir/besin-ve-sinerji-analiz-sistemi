import type { DayData } from '@/api/types';

import { type DayMeal, sessionOf, unsavedMeals } from './chat-session';
import type { Database, Databases } from './database';
import { adviseDay, type DayAdvice } from './day-advice';
import { dayData } from './day-text';
import { foodIndex } from './food-index';
import { localDay } from './format';
import type { Analysis } from './meal-analysis';
import { logData, logSaved, logUnsaved } from './meal-log';
import { isKnown } from './meal-parser';
import { mealsBetween, resetPoint, type StoredMeal } from './meal-store';
import type { Eaten } from './nutrition';
import { getProfile, type StoredProfile } from './profile-store';

async function savedToday(user: Database, profileId: number): Promise<StoredMeal[]> {
  const now = new Date();
  const [year, month, day] = [now.getFullYear(), now.getMonth(), now.getDate()];
  const after = await resetPoint(user, profileId, localDay(now));
  const meals = await mealsBetween(user, profileId, new Date(year, month, day), new Date(year, month, day + 1));
  return meals.filter((m) => m.meal_id > after);
}

const eatenIn = ({ parse }: Analysis): Eaten[] =>
  parse.items.filter(isKnown).map(({ foodId, label, grams }) => ({ foodId, label, grams }));

async function adviseWith(
  catalog: Database,
  profile: StoredProfile,
  saved: StoredMeal[],
  unsaved: Analysis[],
): Promise<DayAdvice> {
  const index = await foodIndex(catalog);
  const items = saved.flatMap((meal) =>
    meal.items.flatMap(({ food_name, amount_g }) => {
      const foodId = index.idOf(food_name);
      return foodId === null ? [] : [{ foodId, label: food_name, grams: amount_g }];
    }),
  );
  return adviseDay(catalog, profile, [...items, ...unsaved.flatMap(eatenIn)], saved.length + unsaved.length);
}

export async function adviceAfter(
  { catalog, user }: Databases,
  profile: StoredProfile,
  meals: DayMeal[],
  latest: Analysis | null,
  replaced: DayMeal | null,
): Promise<DayAdvice> {
  const saved = (await savedToday(user, profile.id)).filter((m) => m.meal_id !== replaced?.mealId);
  const unsaved = unsavedMeals(meals.filter((m) => m !== replaced)).map((m) => m.analysis);
  return adviseWith(catalog, profile, saved, latest ? [...unsaved, latest] : unsaved);
}

export async function today({ catalog, user }: Databases, profileId: number): Promise<DayData> {
  const profile = await getProfile(user, profileId);
  const saved = await savedToday(user, profileId);
  const unsaved = unsavedMeals(sessionOf(profileId).meals);
  const advice = await adviseWith(
    catalog,
    profile,
    saved,
    unsaved.map((m) => m.analysis),
  );
  return { ...dayData(advice), log: logData([...saved.map(logSaved), ...unsaved.map(logUnsaved)]) };
}
