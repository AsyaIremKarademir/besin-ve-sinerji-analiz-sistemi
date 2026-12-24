import Ionicons from '@expo/vector-icons/Ionicons';
import { useFocusEffect } from 'expo-router';
import * as Sharing from 'expo-sharing';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { useChat } from '@/api/chat-context';
import { downloadWeek, errorText, getWeek } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import type { WeekData } from '@/api/types';
import { format, Meter, Panel, SubTitle, toneFill } from '@/components/bits';
import { Disclaimer } from '@/components/disclaimer';
import { SlotFoods } from '@/components/meal-log';
import { NoProfile } from '@/components/no-profile';
import { FILL, usePalette } from '@/theme';
import { Button, Notice } from '@/ui';

type Loaded = { key: string; profileId: number; week?: WeekData; error?: string };
type Kind = 'pdf' | 'csv';

const MIME: Record<Kind, string> = { pdf: 'application/pdf', csv: 'text/csv' };

export default function WeekTab() {
  const p = usePalette();
  const { connection } = useConnection();
  const { profile } = useProfiles();
  const { changes, save } = useChat();
  const [start, setStart] = useState<string | null>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [round, setRound] = useState(0);
  const [sharing, setSharing] = useState<Kind | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const key = `${profile?.id}:${changes}:${round}:${start}`;

  useFocusEffect(
    useCallback(() => {
      if (!connection || !profile) return;
      let live = true;
      const profileId = profile.id;
      getWeek(connection, profileId, start).then(
        (week) => live && setLoaded({ key, profileId, week }),
        (e) => live && setLoaded({ key, profileId, error: errorText(e) }),
      );
      return () => {
        live = false;
      };
    }, [connection, profile, start, key]),
  );

  if (!profile || !connection) return <NoProfile text="Haftalık listeyi görmek için bir profil oluştur." />;
  const current = loaded?.profileId === profile.id ? loaded : null;
  const week = current?.week;

  const share = async (kind: Kind) => {
    if (!week) return;
    setSharing(kind);
    setMessage(null);
    try {
      const file = await downloadWeek(connection, profile.id, week.start, kind);
      if (await Sharing.isAvailableAsync()) {
        await Sharing.shareAsync(file.uri, { mimeType: MIME[kind], dialogTitle: 'Haftalık rapor' });
      } else {
        setMessage('Bu telefonda paylaşma kullanılamıyor.');
      }
    } catch (e) {
      setMessage(errorText(e));
    } finally {
      setSharing(null);
    }
  };

  return (
    <ScrollView
      contentContainerStyle={styles.page}
      refreshControl={
        <RefreshControl refreshing={!!current && current.key !== key} onRefresh={() => setRound((r) => r + 1)} />
      }>
      {!current ? <ActivityIndicator color={p.ink} /> : null}
      {current?.error ? (
        <>
          <Notice tone="error">{current.error}</Notice>
          <Button title="Tekrar dene" kind="secondary" onPress={() => setRound((r) => r + 1)} />
        </>
      ) : null}
      {week ? (
        <>
          <WeekPicker week={week} onPick={setStart} />
          {week.is_current ? (
            <Text style={[styles.small, { color: p.mute }]}>
              Hafta henüz bitmedi; liste her öğünle güncellenir. Tamamlanan hafta geçmiş haftalar arasında kalır.
            </Text>
          ) : null}
          {!save ? (
            <Notice>
              Geçmişe kaydetme kapalı: yeni öğünlerin haftalık listede kalıcı olması için Öğün sekmesindeki “Analizleri
              geçmişe kaydet” seçeneğini aç.
            </Notice>
          ) : null}
          <Stats week={week} />
          <Button
            title="PDF olarak paylaş"
            busy={sharing === 'pdf'}
            disabled={!week.meal_count || sharing === 'csv'}
            onPress={() => share('pdf')}
          />
          <Button
            title="Tablo olarak paylaş (CSV)"
            kind="secondary"
            busy={sharing === 'csv'}
            disabled={!week.meal_count || sharing === 'pdf'}
            onPress={() => share('csv')}
          />
          {message ? <Notice tone="error">{message}</Notice> : null}
          <SubTitle note="Öğün zamanı yazılmayanlar saatine göre yerleştirildi.">Haftanın öğünleri</SubTitle>
          {week.days.map((day) => (
            <Day key={day.date} day={day} />
          ))}
          <Nutrients week={week} />
        </>
      ) : null}
      <Disclaimer />
    </ScrollView>
  );
}

function WeekPicker({ week, onPick }: { week: WeekData; onPick: (start: string) => void }) {
  const p = usePalette();
  const at = week.weeks.findIndex((w) => w.start === week.start);
  const older = week.weeks[at + 1];
  const newer = week.weeks[at - 1];
  const arrow = (target: WeekData['weeks'][number] | undefined, label: string, icon: 'chevron-back' | 'chevron-forward') => (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !target }}
      disabled={!target}
      onPress={() => target && onPick(target.start)}
      style={[styles.arrow, { borderColor: p.rule, backgroundColor: p.card, opacity: target ? 1 : 0.35 }]}>
      <Ionicons name={icon} size={22} color={p.ink} />
    </Pressable>
  );
  return (
    <View style={styles.picker}>
      {arrow(older, 'Önceki kayıtlı hafta', 'chevron-back')}
      <Text accessibilityLiveRegion="polite" style={[styles.weekName, { color: p.ink }]}>
        {week.weeks[at]?.label}
      </Text>
      {arrow(newer, 'Sonraki kayıtlı hafta', 'chevron-forward')}
    </View>
  );
}

function Stats({ week }: { week: WeekData }) {
  const p = usePalette();
  const need = week.need ? `ihtiyaç ${format(week.need.min)}–${format(week.need.max)}` : '';
  const cells = [
    { name: 'Öğün', value: format(week.meal_count), unit: '', note: `${week.logged_days} gün kayıt` },
    { name: 'Haftalık enerji', value: format(week.kcal_total), unit: ' kcal', note: '' },
    { name: 'Günlük ortalama', value: format(week.kcal_average), unit: ' kcal', note: need },
  ];
  return (
    <View style={[styles.box, { borderColor: p.rule, backgroundColor: p.card, backgroundImage: FILL.card }]}>
      {cells.map((c, i) => (
        <View key={c.name} style={[styles.stat, i ? { borderTopWidth: 1, borderTopColor: p.rule } : null]}>
          <View style={styles.fill}>
            <Text style={[styles.body, styles.bold, { color: p.ink }]}>{c.name}</Text>
            {c.note ? <Text style={[styles.small, { color: p.mute }]}>{c.note}</Text> : null}
          </View>
          <Text style={[styles.figure, { color: p.ink }]}>
            {c.value}
            <Text style={[styles.small, { color: p.mute }]}>{c.unit}</Text>
          </Text>
        </View>
      ))}
    </View>
  );
}

function Day({ day }: { day: WeekData['days'][number] }) {
  const p = usePalette();
  return (
    <View style={[styles.box, { borderColor: day.is_today ? p.violet : p.rule, backgroundColor: p.card }]}>
      <View style={styles.dayHead}>
        <Text style={[styles.dayName, { color: day.is_today ? p.cyan : p.ink }]}>
          {day.name}
          <Text style={[styles.small, { color: p.mute }]}>
            {'  '}
            {day.date}
          </Text>
        </Text>
        <Text style={[styles.body, styles.bold, { color: day.meal_count ? p.ink : p.mute }]}>
          {day.meal_count ? `${format(day.kcal)} kcal` : 'Kayıt yok'}
        </Text>
      </View>
      {day.slots.map((slot) => (
        <SlotFoods key={slot.code} slot={slot} />
      ))}
    </View>
  );
}

function Nutrients({ week }: { week: WeekData }) {
  const p = usePalette();
  return (
    <Panel title="Vitamin ve mineraller" left="Günlük ortalama" right="hedefe göre">
      {week.logged_days ? (
        <>
          <Text style={[styles.small, { color: p.mute }]}>
            Günlük ortalama, öğün kaydı olan günlere göre hesaplanır ve günlük hedefinle karşılaştırılır.
          </Text>
          {week.nutrients.map((n) => (
            <View key={n.name} style={styles.nutrient}>
              <View style={styles.dayHead}>
                <Text style={[styles.body, styles.bold, styles.fill, { color: p.ink }]}>{n.name}</Text>
                <Text style={[styles.body, styles.bold, { color: p.ink }]}>%{format(n.percent)}</Text>
              </View>
              <Meter percent={n.percent} fill={toneFill(n.tone)} />
              <Text style={[styles.small, { color: p.mute }]}>
                günde {n.average} · haftada {n.total}
              </Text>
            </View>
          ))}
          {week.partial ? (
            <Text style={[styles.small, { color: p.mute }]}>
              * Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.
            </Text>
          ) : null}
        </>
      ) : (
        <Text style={[styles.small, { color: p.mute }]}>Bu hafta kayıtlı öğün yok.</Text>
      )}
    </Panel>
  );
}

const styles = StyleSheet.create({
  page: { padding: 16, gap: 14, paddingBottom: 32 },
  fill: { flex: 1 },
  body: { fontSize: 15, lineHeight: 21 },
  small: { fontSize: 13, lineHeight: 18 },
  bold: { fontWeight: '700' },
  picker: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  weekName: { flex: 1, textAlign: 'center', fontSize: 15, lineHeight: 21, fontWeight: '700' },
  arrow: { width: 44, height: 44, borderWidth: 1, borderRadius: 22, alignItems: 'center', justifyContent: 'center' },
  box: { borderWidth: 1, borderRadius: 18, padding: 14, gap: 10 },
  stat: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 6 },
  figure: { fontSize: 26, fontWeight: '800' },
  dayHead: { flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', gap: 10 },
  dayName: { fontSize: 17, fontWeight: '800' },
  nutrient: { gap: 5 },
});
