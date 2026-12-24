import { File, Paths } from 'expo-file-system';
import * as Sharing from 'expo-sharing';
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { useChat } from '@/api/chat-context';
import { deleteHistory, deleteMeal, errorText, exportProfile, getHistory } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import type { HistoryEntry } from '@/api/types';
import { Expander } from '@/components/bits';
import { Disclaimer } from '@/components/disclaimer';
import { Markdown } from '@/components/markdown';
import { MealCard } from '@/components/meal-card';
import { NoProfile } from '@/components/no-profile';
import { usePalette } from '@/theme';
import { Button, Notice } from '@/ui';

type Loaded = { key: string; entries?: HistoryEntry[]; error?: string };

export default function HistoryTab() {
  const p = usePalette();
  const { connection } = useConnection();
  const { profile } = useProfiles();
  const { changes } = useChat();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [round, setRound] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const key = `${profile?.id}:${changes}:${round}`;

  useFocusEffect(
    useCallback(() => {
      if (!connection || !profile) return;
      let live = true;
      getHistory(connection, profile.id).then(
        (entries) => live && setLoaded({ key, entries }),
        (e) => live && setLoaded({ key, error: errorText(e) }),
      );
      return () => {
        live = false;
      };
    }, [connection, profile, key]),
  );

  if (!profile || !connection) return <NoProfile text="Geçmişi görmek için bir profil oluştur." />;
  const entries = loaded?.entries ?? [];
  const reload = () => setRound((r) => r + 1);

  const share = async () => {
    setExporting(true);
    setMessage(null);
    try {
      const data = await exportProfile(connection, profile.id);
      const file = new File(Paths.cache, `besin_sinerji_profil_${profile.id}.json`);
      await file.write(JSON.stringify(data, null, 2));
      if (await Sharing.isAvailableAsync()) {
        await Sharing.shareAsync(file.uri, { mimeType: 'application/json', dialogTitle: 'Verilerimi dışa aktar' });
      } else {
        setMessage('Bu telefonda paylaşma kullanılamıyor.');
      }
    } catch (e) {
      setMessage(errorText(e));
    } finally {
      setExporting(false);
    }
  };

  const removeAll = () =>
    Alert.alert('Bütün geçmiş silinsin mi?', 'Bu profile ait bütün öğünler ve analizler kalıcı olarak silinecek.', [
      { text: 'Vazgeç', style: 'cancel' },
      {
        text: 'Evet, sil',
        style: 'destructive',
        onPress: async () => {
          try {
            const { deleted } = await deleteHistory(connection, profile.id);
            setMessage(`${deleted} öğün silindi.`);
            reload();
          } catch (e) {
            setMessage(errorText(e));
          }
        },
      },
    ]);

  const removeOne = (entry: HistoryEntry) =>
    Alert.alert('Bu öğün silinsin mi?', entry.text, [
      { text: 'Vazgeç', style: 'cancel' },
      {
        text: 'Sil',
        style: 'destructive',
        onPress: async () => {
          try {
            await deleteMeal(connection, profile.id, entry.id);
            reload();
          } catch (e) {
            setMessage(errorText(e));
          }
        },
      },
    ]);

  return (
    <ScrollView
      contentContainerStyle={styles.page}
      refreshControl={<RefreshControl refreshing={!!loaded && loaded.key !== key} onRefresh={reload} />}>
      <Button title="Verilerimi dışa aktar (JSON)" kind="secondary" busy={exporting} onPress={share} />
      {message ? <Notice>{message}</Notice> : null}
      {!loaded ? <ActivityIndicator color={p.ink} /> : null}
      {loaded?.error ? <Notice tone="error">{loaded.error}</Notice> : null}
      {loaded?.entries && !entries.length ? (
        <Notice>
          Henüz kaydedilmiş bir analiz yok. Analizlerin saklanması için Öğün sekmesindeki “Analizleri geçmişe kaydet”
          seçeneğini açabilirsin.
        </Notice>
      ) : null}
      {entries.map((entry, i) => {
        const heading = entry.day !== entries[i - 1]?.day ? entry.day : null;
        return (
          <View key={entry.id} style={styles.entry}>
            {heading ? (
              <Text accessibilityRole="header" style={[styles.day, { color: p.ink, borderBottomColor: p.rule }]}>
                {heading}
              </Text>
            ) : null}
            <Expander title={`${entry.time}  ${entry.meal_time}  ${preview(entry.text)}`}>
              <Text style={[styles.quote, { color: p.ink, borderLeftColor: p.violet }]}>{entry.text}</Text>
              {entry.card ? (
                <MealCard card={entry.card} />
              ) : (
                <Text style={[styles.small, { color: p.mute }]}>Hesaplanabilen gıda yok.</Text>
              )}
              {entry.details ? (
                <Expander title="Açıklamaları ve kaynakları göster">
                  <Markdown text={entry.details} size={14} />
                </Expander>
              ) : null}
              <Pressable accessibilityRole="button" onPress={() => removeOne(entry)} style={styles.delete}>
                <Text style={[styles.small, styles.underline, { color: p.warn }]}>Bu öğünü sil</Text>
              </Pressable>
            </Expander>
          </View>
        );
      })}
      {entries.length ? <Button title="Bütün geçmişi sil" kind="secondary" onPress={removeAll} /> : null}
      <Disclaimer />
    </ScrollView>
  );
}

function preview(text: string): string {
  return text.length <= 40 ? text : `${text.slice(0, 37)}...`;
}

const styles = StyleSheet.create({
  page: { padding: 16, gap: 12, paddingBottom: 32 },
  entry: { gap: 8 },
  day: { fontSize: 17, fontWeight: '800', borderBottomWidth: 2, paddingBottom: 4, marginTop: 6 },
  quote: { borderLeftWidth: 4, paddingLeft: 10, fontSize: 15, lineHeight: 21, fontStyle: 'italic' },
  small: { fontSize: 13, lineHeight: 18 },
  underline: { textDecorationLine: 'underline' },
  delete: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
});
