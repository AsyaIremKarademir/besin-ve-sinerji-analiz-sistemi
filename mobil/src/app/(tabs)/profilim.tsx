import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Alert, Linking, ScrollView, StyleSheet, Text, View } from 'react-native';

import { errorText, getDetails, getStatus, type Status } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import type { ProfileDetails } from '@/api/types';
import { format, Panel } from '@/components/bits';
import { Disclaimer } from '@/components/disclaimer';
import { NoteHint } from '@/components/note-hint';
import { PhoneData } from '@/components/phone-data';
import { ProfileCard } from '@/profile-card';
import { profileName } from '@/profile-form';
import { usePalette } from '@/theme';
import { Button, Notice } from '@/ui';

type Loaded = { key: string; details?: ProfileDetails; status?: Status; error?: string };

export default function ProfileTab() {
  const p = usePalette();
  const { connection } = useConnection();
  const { profile, profiles, remove } = useProfiles();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const key = profile ? JSON.stringify(profile) : 'yok';

  useFocusEffect(
    useCallback(() => {
      if (!connection) return;
      let live = true;
      Promise.all([
        profile ? getDetails(connection, profile.id) : Promise.resolve(undefined),
        getStatus(connection),
      ]).then(
        ([details, status]) => live && setLoaded({ key, details, status }),
        (e) => live && setLoaded({ key, error: errorText(e) }),
      );
      return () => {
        live = false;
      };
    }, [connection, profile, key]),
  );

  const details = loaded?.key === key ? loaded.details : undefined;

  const confirmDelete = () => {
    if (!profile) return;
    Alert.alert(
      `${profileName(profile)} silinsin mi?`,
      'Bu profile ait bütün öğün geçmişi ve analizler de kalıcı olarak silinir. Bu işlem geri alınamaz.',
      [
        { text: 'Vazgeç', style: 'cancel' },
        {
          text: 'Profili sil',
          style: 'destructive',
          onPress: async () => {
            try {
              await remove(profile.id);
              setMessage('Profil ve geçmiş silindi.');
            } catch (e) {
              setMessage(errorText(e));
            }
          },
        },
      ],
    );
  };

  return (
    <ScrollView contentContainerStyle={styles.page}>
      {message ? <Notice>{message}</Notice> : null}
      <NoteHint />
      <ProfileCard />

      {details ? (
        <Panel title="Enerji ihtiyacın" left="Günlük tahmin" right="Mifflin-St Jeor">
          <Text style={[styles.range, { color: p.ink }]}>
            {format(details.energy.kcal_min)}–{format(details.energy.kcal_max)}
            <Text style={styles.unit}> kcal</Text>
          </Text>
          <View style={styles.line}>
            <Text style={[styles.body, styles.bold, { color: p.ink }]}>Bazal metabolizma</Text>
            <Text style={[styles.body, { color: p.ink }]}>{format(details.energy.bmr)} kcal</Text>
          </View>
          {details.energy.notes.map((n, i) => (
            <Text key={i} style={[styles.small, { color: p.mute }]}>
              {n}
            </Text>
          ))}
        </Panel>
      ) : null}

      {details?.conditions.items.length ? (
        <Panel title="Sağlık uyarıların" left="Seçtiğin durumlar" right={`${details.conditions.items.length}`}>
          {details.conditions.items.map((c) => (
            <View key={c.name} style={styles.condition}>
              <Text style={[styles.body, styles.bold, { color: p.ink }]}>{c.name}</Text>
              <Text style={[styles.body, { color: p.ink }]}>{c.summary}</Text>
              <Text style={[styles.small, { color: p.mute }]}>
                Kaynak:{' '}
                {c.sources.map((s, i) => (
                  <Text
                    key={s.title}
                    accessibilityRole={s.url ? 'link' : 'text'}
                    onPress={s.url ? () => Linking.openURL(s.url!) : undefined}
                    style={s.url ? [styles.underline, { color: p.cyan }] : undefined}>
                    {s.title}
                    {i < c.sources.length - 1 ? ', ' : ''}
                  </Text>
                ))}
              </Text>
            </View>
          ))}
          {details.conditions.note ? (
            <Text style={[styles.small, { color: p.mute }]}>{details.conditions.note}</Text>
          ) : null}
        </Panel>
      ) : null}

      {loaded?.error ? <Notice tone="error">{loaded.error}</Notice> : null}

      <View style={[styles.section, { borderTopColor: p.rule }]}>
        <Text style={[styles.heading, { color: p.ink }]}>
          {connection?.kind === 'phone' ? 'Telefonda çalışıyor' : 'Bilgisayar bağlantısı'}
        </Text>
        {connection?.kind === 'phone' ? <PhoneData /> : null}
        {loaded?.status ? (
          <Text style={[styles.small, { color: p.mute }]}>
            {connection?.kind === 'phone'
              ? `Gemini anahtarı ${loaded.status.ai_available ? 'kayıtlı' : 'eklenmemiş'}. `
              : 'Bağlı. '}
            Bugün kalan yapay zekâ hakkın: {loaded.status.requests_left}/{loaded.status.daily_limit}.
          </Text>
        ) : null}
        {connection?.kind === 'phone' ? (
          <Button title="Gemini anahtarı" kind="secondary" onPress={() => router.push('/anahtar')} />
        ) : null}
        <Button title="Bağlantıyı değiştir" kind="secondary" onPress={() => router.push('/baglanti')} />
      </View>

      {profile ? (
        <View style={[styles.section, { borderTopColor: p.rule }]}>
          <Text style={[styles.heading, { color: p.ink }]}>Profili sil</Text>
          <Text style={[styles.small, { color: p.mute }]}>
            Bu profile ait bütün öğün geçmişi ve analizler de kalıcı olarak silinir.
            {profiles.length > 1 ? ' Diğer profillerin etkilenmez.' : ''}
          </Text>
          <Button title="Profili sil" kind="secondary" onPress={confirmDelete} />
        </View>
      ) : null}
      <Disclaimer />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  page: { padding: 16, gap: 16, paddingBottom: 32 },
  range: { fontSize: 30, fontWeight: '900' },
  unit: { fontSize: 15, fontWeight: '600' },
  line: { flexDirection: 'row', justifyContent: 'space-between' },
  condition: { gap: 4 },
  body: { fontSize: 15, lineHeight: 21 },
  small: { fontSize: 13, lineHeight: 18 },
  bold: { fontWeight: '700' },
  underline: { textDecorationLine: 'underline' },
  heading: { fontSize: 18, fontWeight: '800' },
  section: { borderTopWidth: 1, paddingTop: 14, gap: 10 },
});
