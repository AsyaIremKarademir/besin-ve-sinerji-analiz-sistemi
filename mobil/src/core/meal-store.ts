import type { Database } from './database';
import { type Analysis, analysisSummary, triggeredRules } from './meal-analysis';
import { isKnown } from './meal-parser';
import { responseText } from './meal-response';

const timestamp = (moment: Date) => moment.toISOString().slice(0, 19).replace('T', ' ');

export async function mealExists(user: Database, mealId: number): Promise<boolean> {
  return (await user.getFirstAsync('SELECT 1 AS found FROM Meal WHERE meal_id = ?', [mealId])) !== null;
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

export async function resetDay(user: Database, profileId: number, day: string): Promise<void> {
  await user.runAsync(
    `INSERT INTO DayReset (user_id, day, last_meal_id)
     VALUES (?, ?, (SELECT COALESCE(MAX(meal_id), 0) FROM Meal WHERE user_id = ?))
     ON CONFLICT (user_id) DO UPDATE SET day = excluded.day, last_meal_id = excluded.last_meal_id`,
    [profileId, day, profileId],
  );
}
