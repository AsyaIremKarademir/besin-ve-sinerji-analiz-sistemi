import { Redirect, router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';

import { errorText, getStatus, type Status } from '@/api/client';
import type { Connection } from '@/api/connection';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import { ProfileCard } from '@/profile-card';
import { usePalette } from '@/theme';
import { Button, Notice } from '@/ui';

type Result = { connection: Connection; round: number; status?: Status; error?: string };

export default function Home() {
  const p = usePalette();
  const { connection, loading } = useConnection();
  const { profile } = useProfiles();
  const [round, setRound] = useState(0);
  const [result, setResult] = useState<Result | null>(null);

  useEffect(() => {
    if (!connection) return;
    let live = true;
    getStatus(connection).then(
      (status) => live && setResult({ connection, round, status }),
      (e) => live && setResult({ connection, round, error: errorText(e) }),
    );
    return () => {
      live = false;
    };
  }, [connection, round]);

  const checking = !result || result.connection !== connection || result.round !== round;
  const status = checking ? null : (result.status ?? null);
  const error = checking ? null : (result.error ?? null);

  if (loading) return <ActivityIndicator style={styles.center} color={p.ink} />;
  if (!connection) return <Redirect href="/baglanti" />;

  return (
    <ScrollView contentContainerStyle={styles.page}>
      <Text style={[styles.title, { color: p.ink }]}>Bu ürün sana uygun mu?</Text>
      <Text style={[styles.lead, { color: p.mute }]}>
        Paketteki içindekiler listesinin fotoğrafını çek, neyin ne olduğunu ve sana uyup uymadığını gör.
      </Text>

      {profile ? <Button title="Etiketi tara" onPress={() => router.push('/tara')} /> : null}

      <ProfileCard />

      {checking ? <ActivityIndicator color={p.ink} /> : null}
      {status ? (
        <Notice tone="good">
          {status.ai_available
            ? `Bugün kalan fotoğraf okuma hakkın: ${status.requests_left}/${status.daily_limit}.`
            : 'Bilgisayarda Gemini anahtarı tanımlı değil, fotoğraf okunamaz; listeyi yazarak kontrol edebilirsin.'}
        </Notice>
      ) : null}
      {error ? <Notice tone="error">{error}</Notice> : null}

      <View style={styles.actions}>
        <Button title="Bağlantıyı yenile" kind="secondary" busy={checking} onPress={() => setRound((r) => r + 1)} />
        <Button title="Bağlantıyı değiştir" kind="secondary" onPress={() => router.push('/baglanti')} />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  center: { flex: 1 },
  page: { padding: 20, gap: 16 },
  title: { fontSize: 28, fontWeight: '800' },
  lead: { fontSize: 16, lineHeight: 23 },
  actions: { gap: 10 },
});
