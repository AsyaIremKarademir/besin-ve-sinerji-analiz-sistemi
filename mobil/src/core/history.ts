import type { HistoryEntry } from '@/api/types';

import { forgetSavedMeals } from './chat-session';
import type { Databases } from './database';
import { ApiError } from './errors';
import { foodIndex } from './food-index';
import { localDay, localTime } from './format';
import { savedCard } from './meal-card';
import { MEAL_TIME_LABELS } from './meal-response';
import { latestMeals, momentOf, removeMeal, removeMeals } from './meal-store';
import { getProfile } from './profile-store';

const SHOWN_MEALS = 50;
const ALL_MEALS = -1;

export async function history({ user }: Databases, profileId: number): Promise<HistoryEntry[]> {
  await getProfile(user, profileId);
  return (await latestMeals(user, profileId, SHOWN_MEALS)).map((meal) => {
    const moment = momentOf(meal.created_at);
    const analysis = meal.analyses.at(-1);
    return {
      id: meal.meal_id,
      day: localDay(moment).split('-').reverse().join('.'),
      time: localTime(moment),
      meal_time: MEAL_TIME_LABELS[meal.meal_time],
      text: meal.raw_text,
      card: analysis ? savedCard(analysis.nutrient_summary, meal.meal_time) : null,
      details: analysis?.response_text ?? null,
    };
  });
}

export async function deleteMeal({ user }: Databases, profileId: number, mealId: number): Promise<{ ok: true }> {
  if (!(await removeMeal(user, profileId, mealId))) throw new ApiError('Öğün bulunamadı. Silinmiş olabilir.', 404);
  forgetSavedMeals(profileId, (id) => id === mealId);
  return { ok: true };
}

export async function deleteHistory({ user }: Databases, profileId: number): Promise<{ deleted: number }> {
  await getProfile(user, profileId);
  const deleted = await removeMeals(user, profileId);
  forgetSavedMeals(profileId, () => true);
  return { deleted };
}

export async function exportData({ catalog, user }: Databases, profileId: number, version: string): Promise<object> {
  const { id, ...profile } = await getProfile(user, profileId);
  const dates = await user.getFirstAsync<{ created_at: string; updated_at: string }>(
    'SELECT created_at, updated_at FROM UserProfile WHERE user_id = ?',
    [profileId],
  );
  const index = await foodIndex(catalog);
  const meals = await latestMeals(user, profileId, ALL_MEALS);
  return {
    exported_at: `${new Date().toISOString().slice(0, 19)}+00:00`,
    app_version: version,
    profile: { ...profile, user_id: id, ...dates },
    meals: meals.map((meal) => ({
      ...meal,
      items: meal.items.map((item) => ({
        ...item,
        food_id: index.idOf(item.food_name),
        confirmed_by_user: item.confirmed_by_user === 1,
      })),
    })),
  };
}
