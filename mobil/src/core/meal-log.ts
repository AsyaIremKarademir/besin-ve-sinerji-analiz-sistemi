import type { MealLogData, MealSlot } from '@/api/types';

import type { DayMeal } from './chat-session';
import type { FoodIndex } from './food-index';
import { capitalize, localDay, localTime } from './format';
import { isKnown } from './meal-parser';
import type { Analysis } from './meal-analysis';
import { momentOf, type StoredMeal } from './meal-store';
import type { Eaten } from './nutrition';

export type LoggedMeal = {
  day: string;
  time: string;
  slot: string;
  text: string;
  foods: { name: string; grams: number | null }[];
  kcal: number | null;
  isSaved: boolean;
};

export const SLOTS: Record<string, string> = {
  breakfast: 'Kahvaltı',
  lunch: 'Öğle',
  dinner: 'Akşam',
  snack: 'Ara öğün',
};

function slotOf(mealTime: string, hour: number): string {
  if (Object.hasOwn(SLOTS, mealTime)) return mealTime;
  if (hour >= 5 && hour < 11) return 'breakfast';
  if (hour >= 11 && hour < 15) return 'lunch';
  return hour >= 18 && hour < 23 ? 'dinner' : 'snack';
}

const whenOf = (mealTime: string, moment: Date) => ({
  day: localDay(moment),
  time: localTime(moment),
  slot: slotOf(mealTime, moment.getHours()),
});

export const logSaved = (meal: StoredMeal): LoggedMeal => ({
  ...whenOf(meal.meal_time, momentOf(meal.created_at)),
  text: meal.raw_text,
  foods: meal.items.map((i) => ({ name: i.food_name, grams: i.amount_g })),
  kcal: meal.analyses.at(-1)?.nutrient_summary.energy.kcal ?? null,
  isSaved: true,
});

export const logUnsaved = ({ analysis, eatenAt }: DayMeal): LoggedMeal => ({
  ...whenOf(analysis.parse.mealTime, eatenAt),
  text: analysis.parse.rawText,
  foods: analysis.parse.items.filter(isKnown).map((i) => ({ name: i.foodName, grams: i.grams })),
  kcal: analysis.comparison.energy.kcal,
  isSaved: false,
});

export const eatenInSaved = (index: FoodIndex, meals: StoredMeal[]): Eaten[] =>
  meals.flatMap((meal) =>
    meal.items.flatMap(({ food_name, amount_g }) => {
      const foodId = index.idOf(food_name);
      return foodId === null ? [] : [{ foodId, label: food_name, grams: amount_g }];
    }),
  );

export const eatenIn = ({ parse }: Analysis): Eaten[] =>
  parse.items.filter(isKnown).map(({ foodId, label, grams }) => ({ foodId, label, grams }));

export const totalKcal = (meals: LoggedMeal[]) => meals.reduce((sum, m) => sum + (m.kcal ?? 0), 0);

export const inTimeOrder = (meals: LoggedMeal[]) =>
  [...meals].sort((a, b) => (a.time === b.time ? 0 : a.time < b.time ? -1 : 1));

export function mealSlots(meals: LoggedMeal[]): MealSlot[] {
  const ordered = inTimeOrder(meals);
  return Object.entries(SLOTS).map(([code, name]) => {
    const inside = ordered.filter((m) => m.slot === code);
    return {
      code,
      name,
      meal_count: inside.length,
      kcal: totalKcal(inside),
      foods: inside.flatMap((m) => m.foods.map((f) => ({ name: capitalize(f.name), grams: f.grams }))),
    };
  });
}

export const logData = (meals: LoggedMeal[]): MealLogData => ({
  meal_count: meals.length,
  kcal: totalKcal(meals),
  slots: mealSlots(meals),
  has_unsaved: meals.some((m) => !m.isSaved),
});
