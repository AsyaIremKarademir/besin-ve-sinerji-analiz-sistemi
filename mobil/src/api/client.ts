import Constants from 'expo-constants';
import { File, Paths } from 'expo-file-system';
import { printToFileAsync } from 'expo-print';

import * as core from '@/core/api';
import { today } from '@/core/day';
import type { Gemini } from '@/core/gemini';
import { ApiError } from '@/core/errors';
import * as records from '@/core/history';
import * as meals from '@/core/meals';
import { week, weekCsv, weekHtml } from '@/core/week';
import { databases } from '@/db/database';

import { loadGeminiKey } from './gemini-key';
import { photoForReading } from './photo';
import type {
  DayData,
  FactsData,
  HistoryEntry,
  LabelResult,
  MealReply,
  Options,
  Profile,
  ProfileDetails,
  ProfileInput,
  ReadResult,
  SavedProfile,
  WeekData,
} from './types';

export type Status = { ai_available: boolean; requests_left: number; daily_limit: number };

const NO_DATA = 'Telefondaki veriler hazırlanamadı. Telefonda boş yer olduğundan emin olup tekrar dene.';

async function openData(): ReturnType<typeof databases> {
  try {
    return await databases();
  } catch (e) {
    console.warn('Telefon verileri hazırlanamadı', String(e));
    throw new ApiError(NO_DATA, 0);
  }
}

async function run<A extends unknown[], T>(
  task: (dbs: Awaited<ReturnType<typeof databases>>, ...args: A) => Promise<T>,
  ...args: A
): Promise<T> {
  try {
    return await task(await openData(), ...args);
  } catch (e) {
    if (!(e instanceof ApiError)) console.warn('İşlem başarısız', String(e));
    throw e;
  }
}

async function requireGemini(): Promise<Gemini> {
  const key = await loadGeminiKey();
  if (!key) throw new ApiError('Bunun için önce Profil sekmesinden Gemini anahtarını ekle.', 503);
  return { key };
}

export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Beklenmeyen bir hata oldu. Tekrar dene.';
}

export async function getStatus(): Promise<Status> {
  return {
    ai_available: (await loadGeminiKey()) !== null,
    requests_left: await run(core.requestsLeft),
    daily_limit: core.DAILY_REQUEST_LIMIT,
  };
}

export async function getFacts(): Promise<FactsData> {
  const { default: facts } = await import('@/assets/data/gida-bilgileri.json');
  return facts as FactsData;
}

export const getOptions = (): Promise<Options> => run(core.options);

export const getProfiles = (): Promise<Profile[]> => run(core.profiles);

export const saveProfile = (input: ProfileInput, id?: number): Promise<SavedProfile> =>
  run(core.saveProfile, input, id);

export const getDetails = (profileId: number): Promise<ProfileDetails> => run(core.details, profileId);

export const deleteProfile = (profileId: number): Promise<unknown> => run(core.deleteProfile, profileId);

export async function readLabel(photoUri: string): Promise<ReadResult> {
  const gemini = await requireGemini();
  return run(core.readLabel, await photoForReading(photoUri), gemini);
}

export const checkLabel = (profileId: number, text: string): Promise<LabelResult> =>
  run(core.checkLabel, profileId, text);

export const explainLabel = async (profileId: number, text: string): Promise<LabelResult> =>
  run(core.explainLabel, profileId, text, await requireGemini());

export async function sendMeal(profileId: number, text: string, save: boolean): Promise<MealReply> {
  const key = await loadGeminiKey();
  return run(meals.sendMeal, profileId, text, save, key ? { key } : undefined);
}

export const clearChat = (profileId: number): Promise<unknown> => run(meals.clearChat, profileId);

export const getToday = (profileId: number): Promise<DayData> => run(today, profileId);

export const getWeek = (profileId: number, start: string | null): Promise<WeekData> =>
  run(week, profileId, start ?? undefined);

const A4_LANDSCAPE = { width: 842, height: 595 };

export async function createWeekFile(profileId: number, start: string, kind: 'pdf' | 'csv'): Promise<File> {
  const target = new File(Paths.cache, `haftalik_rapor_${start}.${kind}`);
  const content = await run(kind === 'pdf' ? weekHtml : weekCsv, profileId, start);
  try {
    if (kind === 'csv') await target.write(content);
    else {
      const { uri } = await printToFileAsync({ html: content, ...A4_LANDSCAPE, textZoom: 100 });
      await new File(uri).move(target, { overwrite: true });
    }
    return target;
  } catch (e) {
    console.warn(`Rapor hazırlanamadı: ${kind}`, String(e));
    throw new ApiError('Rapor hazırlanamadı. Tekrar dene.', 0);
  }
}

export const getHistory = (profileId: number): Promise<HistoryEntry[]> => run(records.history, profileId);

export const deleteHistory = (profileId: number): Promise<{ deleted: number }> => run(records.deleteHistory, profileId);

export const deleteMeal = (profileId: number, mealId: number): Promise<unknown> =>
  run(records.deleteMeal, profileId, mealId);

export const exportProfile = (profileId: number): Promise<unknown> =>
  run(records.exportData, profileId, Constants.expoConfig?.version ?? '');
