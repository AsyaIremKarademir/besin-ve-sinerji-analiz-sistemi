import * as SecureStore from 'expo-secure-store';

export type ComputerConnection = { kind: 'computer'; address: string; key: string };
export type Connection = ComputerConnection | { kind: 'phone' };

export const PHONE: Connection = { kind: 'phone' };

const STORE_KEY = 'baglanti';
const DEFAULT_PORT = '8000';

export function normalizeAddress(raw: string): string | null {
  let text = raw.trim().replace(/\/+$/, '');
  if (!text) return null;
  if (!/^https?:\/\//i.test(text)) text = `http://${text}`;
  const match = /^(https?):\/\/([a-z0-9.-]+)(?::(\d{1,5}))?$/i.exec(text);
  if (!match) return null;
  const port = match[3] ?? DEFAULT_PORT;
  if (Number(port) < 1 || Number(port) > 65535) return null;
  return `${match[1].toLowerCase()}://${match[2].toLowerCase()}:${port}`;
}

export async function loadConnection(): Promise<Connection | null> {
  const stored = await SecureStore.getItemAsync(STORE_KEY);
  if (!stored) return null;
  try {
    const value = JSON.parse(stored) as { kind?: string; address?: string; key?: string };
    if (value.kind === 'phone') return PHONE;
    return value.address && value.key ? { kind: 'computer', address: value.address, key: value.key } : null;
  } catch {
    return null;
  }
}

export async function saveConnection(connection: Connection): Promise<void> {
  await SecureStore.setItemAsync(STORE_KEY, JSON.stringify(connection));
}

export async function forgetConnection(): Promise<void> {
  await SecureStore.deleteItemAsync(STORE_KEY);
}
