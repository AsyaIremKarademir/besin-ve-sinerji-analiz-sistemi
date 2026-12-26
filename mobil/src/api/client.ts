import Constants from 'expo-constants';
import { File, Paths } from 'expo-file-system';
import { printToFileAsync } from 'expo-print';

import * as phone from '@/core/api';
import { today } from '@/core/day';
import type { Gemini } from '@/core/gemini';
import { ApiError } from '@/core/errors';
import * as records from '@/core/history';
import * as meals from '@/core/meals';
import { week, weekCsv, weekHtml } from '@/core/week';
import { databases } from '@/db/database';

import type { Connection } from './connection';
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

export type Status = {
  ok: boolean;
  ai_available: boolean;
  requests_left: number;
  daily_limit: number;
  chat_ai: boolean;
  save_history: boolean;
};

const TIMEOUT_MS = 10000;
const UNREACHABLE =
  "Bilgisayara ulaşılamadı. API açık mı, telefonla bilgisayar aynı Wi-Fi'da mı, adres doğru mu kontrol et.";

const NOT_READY = 'Bu bölüm telefonda henüz hazır değil. Şimdilik bilgisayara bağlanarak kullanabilirsin.';

const SLOW = 'Bilgisayar zamanında cevap vermedi. Biraz sonra tekrar dene.';

export async function call<T>(
  connection: Connection,
  path: string,
  init: RequestInit = {},
  timeoutMs = TIMEOUT_MS,
): Promise<T> {
  if (connection.kind === 'phone') throw new ApiError(NOT_READY, 0);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(connection.address + path, {
      ...init,
      signal: controller.signal,
      headers: { ...init.headers, 'X-Api-Key': connection.key },
    });
  } catch (e) {
    console.warn(`İstek başarısız: ${init.method ?? 'GET'} ${path}`, String(e));
    if (controller.signal.aborted) throw new ApiError(SLOW, 0);
    throw new ApiError(UNREACHABLE, 0);
  } finally {
    clearTimeout(timer);
  }
  const body = await response.json().catch(() => null);
  if (response.ok) return body as T;
  if (response.status === 401) throw new ApiError('Bağlantı anahtarı yanlış. Bilgisayardaki anahtarı tekrar yaz.', 401);
  const detail = body && typeof body.detail === 'string' ? body.detail : 'Bilgisayardaki uygulama bir hata verdi.';
  throw new ApiError(detail, response.status);
}

async function onPhone<A extends unknown[], T>(
  task: (dbs: Awaited<ReturnType<typeof databases>>, ...args: A) => Promise<T>,
  ...args: A
): Promise<T> {
  try {
    return await task(await databases(), ...args);
  } catch (e) {
    if (!(e instanceof ApiError)) console.warn('Telefonda işlem başarısız', String(e));
    throw e;
  }
}

async function phoneGemini(): Promise<Gemini> {
  const key = await loadGeminiKey();
  if (!key) throw new ApiError('Bunun için önce Profil sekmesinden Gemini anahtarını ekle.', 503);
  return { key };
}

async function phoneStatus(): Promise<Status> {
  const key = await loadGeminiKey();
  return {
    ok: true,
    ai_available: key !== null,
    requests_left: await onPhone(phone.requestsLeft),
    daily_limit: phone.DAILY_REQUEST_LIMIT,
    chat_ai: key !== null,
    save_history: false,
  };
}

export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Beklenmeyen bir hata oldu. Tekrar dene.';
}

export function getStatus(connection: Connection): Promise<Status> {
  if (connection.kind === 'phone') return phoneStatus();
  return call<Status>(connection, '/status');
}

async function phoneFacts(): Promise<FactsData> {
  const { default: facts } = await import('@/assets/data/gida-bilgileri.json');
  return facts as FactsData;
}

export function getFacts(connection: Connection): Promise<FactsData> {
  if (connection.kind === 'phone') return phoneFacts();
  return call<FactsData>(connection, '/facts');
}

export function getOptions(connection: Connection): Promise<Options> {
  if (connection.kind === 'phone') return onPhone(phone.options);
  return call<Options>(connection, '/options');
}

export function getProfiles(connection: Connection): Promise<Profile[]> {
  if (connection.kind === 'phone') return onPhone(phone.profiles);
  return call<Profile[]>(connection, '/profiles');
}

export function saveProfile(connection: Connection, input: ProfileInput, id?: number): Promise<SavedProfile> {
  if (connection.kind === 'phone') return onPhone(phone.saveProfile, input, id);
  return call<SavedProfile>(connection, id === undefined ? '/profiles' : `/profiles/${id}`, {
    method: id === undefined ? 'POST' : 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
}

const READ_TIMEOUT_MS = 120000;

export async function readLabel(connection: Connection, photoUri: string): Promise<ReadResult> {
  if (connection.kind === 'phone') {
    const gemini = await phoneGemini();
    return onPhone(phone.readLabel, await photoForReading(photoUri), gemini);
  }
  const form = new FormData();
  form.append('photo', new File(photoUri));
  return call<ReadResult>(connection, '/label/read', { method: 'POST', body: form }, READ_TIMEOUT_MS);
}

export function checkLabel(connection: Connection, profileId: number, text: string): Promise<LabelResult> {
  if (connection.kind === 'phone') return onPhone(phone.checkLabel, profileId, text);
  return call<LabelResult>(connection, '/label/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ profile_id: profileId, text }),
  });
}

export async function explainLabel(connection: Connection, profileId: number, text: string): Promise<LabelResult> {
  if (connection.kind === 'phone') return onPhone(phone.explainLabel, profileId, text, await phoneGemini());
  return call<LabelResult>(
    connection,
    '/label/explain',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile_id: profileId, text }),
    },
    READ_TIMEOUT_MS,
  );
}

const CHAT_TIMEOUT_MS = 90000;

export async function sendMeal(
  connection: Connection,
  profileId: number,
  text: string,
  save: boolean,
): Promise<MealReply> {
  if (connection.kind === 'phone') {
    const key = await loadGeminiKey();
    return onPhone(meals.sendMeal, profileId, text, save, key ? { key } : undefined);
  }
  return call<MealReply>(
    connection,
    '/meals/chat',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile_id: profileId, text, save }),
    },
    CHAT_TIMEOUT_MS,
  );
}

export function clearChat(connection: Connection, profileId: number): Promise<unknown> {
  if (connection.kind === 'phone') return onPhone(meals.clearChat, profileId);
  return call(connection, `/meals/chat/${profileId}`, { method: 'DELETE' });
}

export function getToday(connection: Connection, profileId: number): Promise<DayData> {
  if (connection.kind === 'phone') return onPhone(today, profileId);
  return call<DayData>(connection, `/profiles/${profileId}/today`);
}

export function getWeek(connection: Connection, profileId: number, start: string | null): Promise<WeekData> {
  if (connection.kind === 'phone') return onPhone(week, profileId, start ?? undefined);
  return call<WeekData>(connection, `/profiles/${profileId}/week${start ? `?start=${start}` : ''}`);
}

const DOWNLOAD_TIMEOUT_MS = 30000;
const A4_LANDSCAPE = { width: 842, height: 595 };

async function createWeekFile(profileId: number, start: string, kind: 'pdf' | 'csv', target: File): Promise<File> {
  const content = await onPhone(kind === 'pdf' ? weekHtml : weekCsv, profileId, start);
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

export async function downloadWeek(
  connection: Connection,
  profileId: number,
  start: string,
  kind: 'pdf' | 'csv',
): Promise<File> {
  const target = new File(Paths.cache, `haftalik_rapor_${start}.${kind}`);
  if (connection.kind === 'phone') return createWeekFile(profileId, start, kind, target);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), DOWNLOAD_TIMEOUT_MS);
  try {
    return await File.downloadFileAsync(
      `${connection.address}/profiles/${profileId}/week/${kind}?start=${start}`,
      target,
      { headers: { 'X-Api-Key': connection.key }, idempotent: true, signal: controller.signal },
    );
  } catch (e) {
    console.warn(`Rapor indirilemedi: ${kind}`, String(e));
    throw new ApiError(
      controller.signal.aborted ? SLOW : 'Rapor indirilemedi. Bağlantıyı kontrol edip tekrar dene.',
      0,
    );
  } finally {
    clearTimeout(timer);
  }
}

export function getHistory(connection: Connection, profileId: number): Promise<HistoryEntry[]> {
  if (connection.kind === 'phone') return onPhone(records.history, profileId);
  return call<HistoryEntry[]>(connection, `/profiles/${profileId}/history`);
}

export function deleteHistory(connection: Connection, profileId: number): Promise<{ deleted: number }> {
  if (connection.kind === 'phone') return onPhone(records.deleteHistory, profileId);
  return call<{ deleted: number }>(connection, `/profiles/${profileId}/history`, { method: 'DELETE' });
}

export function deleteMeal(connection: Connection, profileId: number, mealId: number): Promise<unknown> {
  if (connection.kind === 'phone') return onPhone(records.deleteMeal, profileId, mealId);
  return call(connection, `/profiles/${profileId}/history/${mealId}`, { method: 'DELETE' });
}

export function exportProfile(connection: Connection, profileId: number): Promise<unknown> {
  if (connection.kind === 'phone') return onPhone(records.exportData, profileId, Constants.expoConfig?.version ?? '');
  return call(connection, `/profiles/${profileId}/export`);
}

export function getDetails(connection: Connection, profileId: number): Promise<ProfileDetails> {
  if (connection.kind === 'phone') return onPhone(phone.details, profileId);
  return call<ProfileDetails>(connection, `/profiles/${profileId}/details`);
}

export function deleteProfile(connection: Connection, profileId: number): Promise<unknown> {
  if (connection.kind === 'phone') return onPhone(phone.deleteProfile, profileId);
  return call(connection, `/profiles/${profileId}`, { method: 'DELETE' });
}
