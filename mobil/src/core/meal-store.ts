import type { Database } from './database';
import { type Analysis, analysisSummary, type MealSummary, triggeredRules } from './meal-analysis';
import { isKnown } from './meal-parser';
import { responseText } from './meal-response';

export type StoredItem = {
  meal_item_id: number;
  food_name: string;
  matched_text: string;
  portion_status: string;
  match_confidence: number;
  amount_g: number | null;
  portion_note: string | null;
  confirmed_by_user: number;
};
export type StoredAnalysis = {
  result_id: number;
  meal_id: number;
  nutrient_summary: MealSummary;
  triggered_rules: unknown[];
  response_text: string;
  created_at: string;
};
type MealRow = { meal_id: number; raw_text: string; meal_time: string; created_at: string; user_id: number };
export type StoredMeal = MealRow & { items: StoredItem[]; analyses: StoredAnalysis[] };

export const timestamp = (moment: Date) => moment.toISOString().slice(0, 19).replace('T', ' ');
export const momentOf = (stored: string) => new Date(`${stored.replace(' ', 'T')}Z`);

async function complete(user: Database, meals: MealRow[]): Promise<StoredMeal[]> {
  const found: StoredMeal[] = [];
  for (const meal of meals) {
    const items = await user.getAllAsync<StoredItem>(
      `SELECT meal_item_id, food_name, matched_text, portion_status, match_confidence, amount_g, portion_note,
       confirmed_by_user FROM MealItem WHERE meal_id = ? ORDER BY meal_item_id`,
      [meal.meal_id],
    );
    const analyses = await user.getAllAsync<
      Omit<StoredAnalysis, 'nutrient_summary' | 'triggered_rules'> & {
        nutrient_summary: string;
        triggered_rules: string;
      }
    >(
      `SELECT result_id, meal_id, nutrient_summary, triggered_rules, response_text, created_at
       FROM AnalysisResult WHERE meal_id = ? ORDER BY result_id`,
      [meal.meal_id],
    );
    found.push({
      ...meal,
      items,
      analyses: analyses.map((a) => ({
        ...a,
        nutrient_summary: JSON.parse(a.nutrient_summary) as MealSummary,
        triggered_rules: JSON.parse(a.triggered_rules) as unknown[],
      })),
    });
  }
  return found;
}

export async function latestMeals(user: Database, profileId: number, limit: number): Promise<StoredMeal[]> {
  const rows = await user.getAllAsync<MealRow>(
    `SELECT meal_id, raw_text, meal_time, created_at, user_id FROM Meal WHERE user_id = ?
     ORDER BY created_at DESC, meal_id DESC LIMIT ?`,
    [profileId, limit],
  );
  return complete(user, rows);
}

export async function mealsBetween(user: Database, profileId: number, from: Date, until: Date): Promise<StoredMeal[]> {
  const rows = await user.getAllAsync<MealRow>(
    `SELECT meal_id, raw_text, meal_time, created_at, user_id FROM Meal
     WHERE user_id = ? AND created_at >= ? AND created_at < ? ORDER BY created_at, meal_id`,
    [profileId, timestamp(from), timestamp(until)],
  );
  return complete(user, rows);
}

export async function mealTimes(user: Database, profileId: number): Promise<Date[]> {
  const rows = await user.getAllAsync<{ created_at: string }>('SELECT created_at FROM Meal WHERE user_id = ?', [
    profileId,
  ]);
  return rows.map((row) => momentOf(row.created_at));
}

export async function storeMeal(
  user: Database,
  profileId: number,
  analysis: Analysis,
  eatenAt: Date,
  replacedId: number | null,
): Promise<number> {
  const { parse } = analysis;
  let mealId = 0;
  await user.withTransactionAsync(async () => {
    const added = await user.runAsync(
      'INSERT INTO Meal (user_id, raw_text, meal_time, created_at) VALUES (?, ?, ?, ?)',
      [profileId, parse.rawText, parse.mealTime, timestamp(eatenAt)],
    );
    mealId = added.lastInsertRowId;
    for (const item of parse.items.filter(isKnown))
      await user.runAsync(
        `INSERT INTO MealItem (meal_id, food_name, matched_text, amount_g, portion_status, portion_note, match_confidence)
         VALUES (?, ?, ?, ?, ?, ?, ?)`,
        [
          mealId,
          item.foodName,
          item.text,
          item.grams,
          item.portionStatus,
          [item.portionNote, item.estimateText].filter(Boolean).join(' ') || null,
          item.confidence,
        ],
      );
    await user.runAsync(
      'INSERT INTO AnalysisResult (meal_id, nutrient_summary, triggered_rules, response_text) VALUES (?, ?, ?, ?)',
      [
        mealId,
        JSON.stringify(analysisSummary(analysis)),
        JSON.stringify(triggeredRules(analysis)),
        responseText(analysis.response),
      ],
    );
    if (replacedId !== null) await user.runAsync('DELETE FROM Meal WHERE meal_id = ?', [replacedId]);
  });
  return mealId;
}

export async function removeMeal(user: Database, profileId: number, mealId: number): Promise<boolean> {
  return (await user.runAsync('DELETE FROM Meal WHERE meal_id = ? AND user_id = ?', [mealId, profileId])).changes > 0;
}

export async function removeMeals(user: Database, profileId: number): Promise<number> {
  return (await user.runAsync('DELETE FROM Meal WHERE user_id = ?', [profileId])).changes;
}

export async function clearDay(user: Database, profileId: number, day: string, mealIds: number[]): Promise<void> {
  await user.withTransactionAsync(async () => {
    for (const mealId of mealIds) await removeMeal(user, profileId, mealId);
    await user.runAsync(
      `INSERT INTO DayReset (user_id, day, last_meal_id)
       VALUES (?, ?, (SELECT COALESCE(MAX(meal_id), 0) FROM Meal WHERE user_id = ?))
       ON CONFLICT (user_id) DO UPDATE SET day = excluded.day, last_meal_id = excluded.last_meal_id`,
      [profileId, day, profileId],
    );
  });
}

export async function resetPoint(user: Database, profileId: number, day: string): Promise<number> {
  const row = await user.getFirstAsync<{ last: number }>(
    'SELECT last_meal_id AS last FROM DayReset WHERE user_id = ? AND day = ?',
    [profileId, day],
  );
  return row?.last ?? 0;
}
