import type { MealReply } from '@/api/types';

import { type ChatResult, chatAbout, type Turn } from './chat';
import { forgetSession, sessionOf } from './chat-session';
import type { Databases } from './database';
import { ApiError } from './errors';
import { foodIndex } from './food-index';
import { localDay } from './format';
import { type Content, type Gemini, GeminiFailure, REJECTED_KEY } from './gemini';
import { analyzeMeal } from './meal-analysis';
import { mealReply, ruleText } from './meal-card';
import { actionInText, applyChange } from './meal-change';
import { isKnown, MEAL_TEXT_MAX_LENGTH, parseMeal } from './meal-parser';
import { responseText } from './meal-response';
import { clearDay, storeMeal } from './meal-store';
import { getProfile } from './profile-store';

const FALLBACK_NOTE = 'Sohbet asistanına şu an ulaşılamadı; öğünü kural tabanlı ayrıştırıcıyla analiz ettim.';

async function parseByRules(
  { databases, profile, index, text, meals }: Turn,
  note: string | null,
): Promise<ChatResult> {
  const written = parseMeal(index, text);
  const { parse, replaced } = written.items.some(isKnown)
    ? applyChange(index, meals, written, actionInText(meals, text, written))
    : { parse: written, replaced: null };
  return { text: null, note, analysis: await analyzeMeal(databases.catalog, parse, profile), replaced, history: null };
}

function failureNote(error: unknown): string {
  if (!(error instanceof GeminiFailure)) {
    console.warn('Sohbet asistanı hata verdi', String(error));
    return `_${FALLBACK_NOTE}_`;
  }
  if (error.isRejected) return `_${REJECTED_KEY} Bu öğünü kural tabanlı ayrıştırıcıyla analiz ettim._`;
  return `_${FALLBACK_NOTE}${error.reason ? ` (Gemini: ${error.reason})` : ''}_`;
}

async function answer(turn: Turn, gemini: Gemini | undefined, history: Content[]): Promise<ChatResult> {
  if (!gemini) return parseByRules(turn, null);
  try {
    return await chatAbout(turn, gemini, history);
  } catch (e) {
    return parseByRules(turn, failureNote(e));
  }
}

export async function sendMeal(
  databases: Databases,
  profileId: number,
  raw: string,
  save: boolean,
  gemini?: Gemini,
): Promise<MealReply> {
  const text = raw.trim();
  if (!text) throw new ApiError('Önce yediklerini yaz.', 422);
  if ([...text].length > MEAL_TEXT_MAX_LENGTH)
    throw new ApiError(`Öğün metni en fazla ${MEAL_TEXT_MAX_LENGTH} karakter olabilir`, 422);
  const { catalog, user } = databases;
  const profile = await getProfile(user, profileId);
  const session = sessionOf(profileId);
  const { meals } = session;
  const turn = { databases, profile, index: await foodIndex(catalog), text, meals };
  const { analysis, replaced, note, history, ...reply } = await answer(turn, gemini, session.history);
  if (history) session.history = history;
  if (!analysis) return { text: reply.text!, card: null, saved: false };

  const eatenAt = replaced?.eatenAt ?? new Date();
  const replacedId = replaced?.mealId ?? null;
  const hasFood = analysis.meal.foods.length > 0;
  const saves = (save && hasFood) || replacedId !== null;
  const mealId = saves ? await storeMeal(user, profileId, analysis, eatenAt, replacedId) : null;
  if (hasFood || replacedId !== null) session.meals = session.meals.filter((m) => m !== replaced);
  if (!hasFood) {
    const full = [...(note ? [note] : []), responseText(analysis.response)].join('\n\n');
    return { text: reply.text ?? full, card: null, saved: false };
  }
  session.meals = [...session.meals, { analysis, eatenAt, mealId }];
  return mealReply(analysis, reply.text ?? ruleText(analysis, note), saves);
}

export async function clearChat({ user }: Databases, profileId: number): Promise<{ ok: true }> {
  await getProfile(user, profileId);
  const mealIds = sessionOf(profileId).meals.flatMap(({ mealId }) => mealId ?? []);
  await clearDay(user, profileId, localDay(), mealIds);
  forgetSession(profileId);
  return { ok: true };
}
