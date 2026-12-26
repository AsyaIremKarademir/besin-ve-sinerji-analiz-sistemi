import { localDay } from './format';
import type { Content } from './gemini';
import type { Analysis } from './meal-analysis';

export type DayMeal = { analysis: Analysis; eatenAt: Date; mealId: number | null };
export type ChatSession = { day: string; meals: DayMeal[]; history: Content[] };

const sessions = new Map<number, ChatSession>();

export function sessionOf(profileId: number): ChatSession {
  let session = sessions.get(profileId);
  if (session?.day !== localDay()) {
    session = { day: localDay(), meals: [], history: [] };
    sessions.set(profileId, session);
  }
  return session;
}

export const unsavedMeals = (meals: DayMeal[]) => meals.filter((meal) => meal.mealId === null);

export function forgetSavedMeals(profileId: number, isDeleted: (mealId: number) => boolean): void {
  const session = sessionOf(profileId);
  session.meals = session.meals.filter(({ mealId }) => mealId === null || !isDeleted(mealId));
}

export function forgetSession(profileId: number): void {
  sessions.delete(profileId);
}
