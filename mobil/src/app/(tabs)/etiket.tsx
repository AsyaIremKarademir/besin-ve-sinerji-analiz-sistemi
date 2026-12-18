import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ScrollView, StyleSheet, Text } from 'react-native';

import { errorText, getStatus, type Status } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import { NoProfile } from '@/components/no-profile';
import { usePalette } from '@/theme';
import { Button, Notice } from '@/ui';

export default function LabelTab() {
  const p = usePalette();
  const { connection } = useConnection();
  const { profile } = useProfiles();
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);

  useFocusEffect(
    useCallback(() => {
      if (!connection) return;
      let live = true;
      getStatus(connection).then(
        (value) => {
          if (!live) return;
          setStatus(value);
          setError(null);
        },
        (e) => live && setError(errorText(e)),
      );
      return () => {
        live = false;
      };
    }, [connection]),
  );

  if (!profile) return <NoProfile text="Etiket kontrolünde sana özel uyarı çıkması için önce bir profil oluştur." />;

  return (
    <ScrollView contentContainerStyle={styles.page}>
      <Text style={[styles.title, { color: p.ink }]}>Bu ürün sana uygun mu?</Text>
      <Text style={[styles.lead, { color: p.mute }]}>
        Paketteki içindekiler listesinin fotoğrafını çek, neyin ne olduğunu ve sana uyup uymadığını gör.
      </Text>
      <Button title="Etiketi tara" onPress={() => router.push('/tara')} />
      {status ? (
        <Notice>
          {status.ai_available
            ? `Bugün kalan fotoğraf okuma hakkın: ${status.requests_left}/${status.daily_limit}.`
            : 'Bilgisayarda Gemini anahtarı tanımlı değil, fotoğraf okunamaz; listeyi yazarak kontrol edebilirsin.'}
        </Notice>
      ) : null}
      {error ? <Notice tone="error">{error}</Notice> : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  page: { padding: 20, gap: 16 },
  title: { fontSize: 28, fontWeight: '800' },
  lead: { fontSize: 16, lineHeight: 23 },
});
