import type { Connection } from './connection';
import type { Options, Profile, ProfileInput, SavedProfile } from './types';

export type Status = {
  ok: boolean;
  ai_available: boolean;
  requests_left: number;
  daily_limit: number;
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

const TIMEOUT_MS = 10000;
const UNREACHABLE =
  "Bilgisayara ulaşılamadı. API açık mı, telefonla bilgisayar aynı Wi-Fi'da mı, adres doğru mu kontrol et.";

export async function call<T>(
  connection: Connection,
  path: string,
  init: RequestInit = {},
  timeoutMs = TIMEOUT_MS,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(connection.address + path, {
      ...init,
      signal: controller.signal,
      headers: { ...init.headers, 'X-Api-Key': connection.key },
    });
  } catch {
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

export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Beklenmeyen bir hata oldu. Tekrar dene.';
}

export function getStatus(connection: Connection): Promise<Status> {
  return call<Status>(connection, '/status');
}

export function getOptions(connection: Connection): Promise<Options> {
  return call<Options>(connection, '/options');
}

export function getProfiles(connection: Connection): Promise<Profile[]> {
  return call<Profile[]>(connection, '/profiles');
}

export function saveProfile(connection: Connection, input: ProfileInput, id?: number): Promise<SavedProfile> {
  return call<SavedProfile>(connection, id === undefined ? '/profiles' : `/profiles/${id}`, {
    method: id === undefined ? 'POST' : 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
}
