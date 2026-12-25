import { router } from 'expo-router';

import { Button, Notice } from '@/ui';

export function KeyHint() {
  return (
    <>
      <Notice>
        Fotoğraf okumak ve bilinmeyen içerikleri yapay zekâya sormak için Gemini anahtarını ekle. Anahtar olmadan da
        listeyi yazarak kontrol edebilirsin.
      </Notice>
      <Button title="Gemini anahtarı ekle" kind="secondary" onPress={() => router.push('/anahtar')} />
    </>
  );
}
