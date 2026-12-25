import * as SecureStore from 'expo-secure-store';

import { ApiError } from '@/core/errors';
import { checkGeminiKey } from '@/core/gemini';

const STORE_KEY = 'gemini_anahtari';

export function loadGeminiKey(): Promise<string | null> {
  return SecureStore.getItemAsync(STORE_KEY);
}

export async function saveGeminiKey(raw: string): Promise<void> {
  const key = raw.trim();
  if (!/^[\x21-\x7e]{20,}$/.test(key))
    throw new ApiError('Bu bir Gemini anahtarına benzemiyor. Anahtarın tamamını boşluksuz yapıştır.', 422);
  await checkGeminiKey({ key });
  await SecureStore.setItemAsync(STORE_KEY, key);
}

export async function forgetGeminiKey(): Promise<void> {
  await SecureStore.deleteItemAsync(STORE_KEY);
}
