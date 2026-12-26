import type { DayMeal } from './chat-session';
import type { FoodIndex } from './food-index';
import { fillsMissingAmount, mergeMeals, repeatsWholeMeal } from './meal-merge';
import { asksToAdd, isKnown, type MealParse, parseMeal } from './meal-parser';
import { fold, normalize } from './normalize';

export type MealAction = 'yeni_ogun' | 'ekle' | 'duzelt';
export type MealChange = { parse: MealParse; replaced: DayMeal | null };

const ADDING_WORDS = ['ilave', 'unuttum', 'unutmusum'];

function mealAt(meals: DayMeal[], mealTime: string, correct = false): DayMeal | null {
  const last = meals.at(-1) ?? null;
  if (mealTime === 'unknown') return last;
  const sameTime = (wanted: string) => meals.findLast((m) => m.analysis.parse.mealTime === wanted);
  return sameTime(mealTime) ?? sameTime('unknown') ?? (correct ? last : null);
}

export function actionInText(meals: DayMeal[], text: string, change: MealParse): MealAction {
  const target = mealAt(meals, change.mealTime);
  if (!target) return 'yeni_ogun';
  const words = fold(normalize(text)).split(' ');
  const adding = asksToAdd(text) || words.some((word) => ADDING_WORDS.some((start) => word.startsWith(start)));
  return adding || fillsMissingAmount(target.analysis.parse, change) ? 'ekle' : 'yeni_ogun';
}

export function applyChange(
  index: FoodIndex,
  meals: DayMeal[],
  change: MealParse,
  action: MealAction,
  removed: string[] = [],
): MealChange {
  const correct = action === 'duzelt';
  const target = mealAt(meals, change.mealTime, correct);
  if (!target) return { parse: change, replaced: null };
  const { parse } = target.analysis;
  const mentioned = new Set(
    parseMeal(index, change.rawText)
      .items.filter(isKnown)
      .map((i) => i.foodId),
  );
  if (!correct && action !== 'ekle' && !repeatsWholeMeal(parse, change, mentioned))
    return { parse: change, replaced: null };
  return { parse: mergeMeals(parse, change, mentioned, removed, correct), replaced: target };
}
