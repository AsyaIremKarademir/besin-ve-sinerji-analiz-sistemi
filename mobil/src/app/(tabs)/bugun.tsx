import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';

import { useChat } from '@/api/chat-context';
import { errorText, getToday } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import type { DayData } from '@/api/types';
import { format, MacroBar, Meter, NutrientLine } from '@/components/bits';
import { NoProfile } from '@/components/no-profile';
import { usePalette } from '@/theme';
import { Notice } from '@/ui';

type Loaded = { key: string; day?: DayData; error?: string };

export default function TodayTab() {
  const p = usePalette();
  const { connection } = useConnection();
  const { profile } = useProfiles();
  const { changes } = useChat();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [round, setRound] = useState(0);
  const key = `${profile?.id}:${changes}:${round}`;

  useFocusEffect(
    useCallback(() => {
      if (!connection || !profile) return;
      let live = true;
      getToday(connection, profile.id).then(
        (day) => live && setLoaded({ key, day }),
        (e) => live && setLoaded({ key, error: errorText(e) }),
      );
      return () => {
        live = false;
      };
    }, [connection, profile, key]),
  );

  if (!profile) return <NoProfile text="Günlük durumunu görmek için bir profil oluştur." />;
  const day = loaded?.day;
  const refreshing = !!loaded && loaded.key !== key;

  return (
    <ScrollView
      contentContainerStyle={styles.page}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => setRound((r) => r + 1)} />}>
      {!loaded ? <ActivityIndicator color={p.ink} /> : null}
      {loaded?.error ? <Notice tone="error">{loaded.error}</Notice> : null}
      {day ? <Day day={day} /> : null}
    </ScrollView>
  );
}

function Day({ day }: { day: DayData }) {
  const p = usePalette();
  const need = day.need ? `${format(day.need.min)}–${format(day.need.max)} kcal` : '–';
  return (
    <>
      {!day.meal_count ? (
        <Notice>
          Bugün henüz analiz edilmiş bir öğün yok. Öğün sekmesinde yediklerini yazdıkça günlük toplamın ve önerilerin
          burada güncellenir.
        </Notice>
      ) : null}

      {day.gauge && day.need ? <Gauge kcal={day.gauge.kcal} state={day.gauge.state} need={day.need} /> : null}
      {day.gauge ? <MacroBar macros={day.macros} detailed /> : null}

      <View style={[styles.label, { borderColor: p.ink }]}>
        <Text style={[styles.labelTitle, { color: p.ink }]}>Besin değerleri</Text>
        <View style={[styles.serving, { borderColor: p.ink }]}>
          <Text style={[styles.small, styles.bold, { color: p.ink }]}>Bugün</Text>
          <Text style={[styles.small, { color: p.ink }]}>
            {day.meal_count ? `${day.meal_count} öğün` : 'Henüz öğün yok'}
          </Text>
        </View>
        {!day.gauge ? (
          <View style={styles.energy}>
            <View>
              <Text style={[styles.body, styles.bold, { color: p.ink }]}>Enerji</Text>
              <Text style={[styles.small, { color: p.mute }]}>günlük ihtiyaç {need}</Text>
            </View>
            <Text style={[styles.big, { color: p.ink }]}>{format(day.kcal)}</Text>
          </View>
        ) : null}
        <Text style={[styles.small, styles.right, { color: p.mute }]}>Günlük hedefe göre</Text>
        {day.nutrients.map((row) => (
          <NutrientLine key={row.name} row={row} />
        ))}
        {day.partial ? (
          <Text style={[styles.small, { color: p.mute }]}>
            * Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.
          </Text>
        ) : null}
      </View>

      {day.gaps.length ? (
        <View style={styles.list}>
          <Text style={[styles.heading, { color: p.ink }]}>Sonraki öğünlerinde bunlara yer aç</Text>
          <Text style={[styles.small, { color: p.mute }]}>
            En çok eksik kalan besin ögeleri ve birer porsiyonunun katkısı
          </Text>
          {day.gaps.map((gap) => (
            <View key={gap.name} style={[styles.gap, { borderColor: p.rule }]}>
              <View style={styles.gapTop}>
                <View style={styles.fill}>
                  <Text style={[styles.gapName, { color: p.ink }]}>{gap.name}</Text>
                  <Text style={[styles.small, { color: p.mute }]}>{gap.text}</Text>
                </View>
                <Text style={[styles.gapPercent, { color: p.ink }]}>%{format(gap.percent)}</Text>
              </View>
              {gap.foods.length ? (
                gap.foods.map((f) => (
                  <View key={f.name} style={styles.food}>
                    <Text style={[styles.body, styles.bold, { color: p.ink }]}>{f.name}</Text>
                    <Text style={[styles.small, { color: p.mute }]}>{f.portion}</Text>
                    <Meter percent={f.percent} color={p.leaf} />
                    <Text style={[styles.small, { color: p.ink }]}>{f.gain}</Text>
                    <Text style={[styles.small, { color: p.mute }]}>{f.half}</Text>
                    {f.also ? <Text style={[styles.small, { color: p.mute }]}>{f.also}</Text> : null}
                  </View>
                ))
              ) : (
                <Text style={[styles.small, { color: p.mute }]}>
                  Profiline uygun, bu açığı kapatacak bir gıda bulamadım.
                </Text>
              )}
            </View>
          ))}
        </View>
      ) : day.all_met ? (
        <Notice tone="good">Takip edilen bütün besin ögelerinde günlük hedefine ulaştın.</Notice>
      ) : null}

      {day.notes.length ? (
        <View style={styles.list}>
          {day.notes.map((n, i) => (
            <Text key={i} style={[styles.small, { color: p.mute }]}>
              {n}
            </Text>
          ))}
        </View>
      ) : null}
    </>
  );
}

function Gauge({ kcal, state, need }: { kcal: number; state: string; need: { min: number; max: number } }) {
  const p = usePalette();
  const top = Math.max(need.max * 1.12, kcal * 1.05);
  const start = (need.min / top) * 100;
  const end = (need.max / top) * 100;
  const now = Math.min((kcal / top) * 100, 100);
  return (
    <View style={styles.gauge} accessible accessibilityLabel={`${format(kcal)} kilokalori. ${state}`}>
      <Text style={[styles.gaugeKcal, { color: p.ink }]}>
        {format(kcal)}
        <Text style={styles.unit}> kcal</Text>
      </Text>
      <Text style={[styles.body, { color: p.ink }]}>{state}</Text>
      <View style={[styles.track, { backgroundColor: p.track }]}>
        <View
          style={[
            styles.need,
            { left: `${start}%`, width: `${end - start}%`, backgroundColor: p.hatch, borderColor: p.lentil },
          ]}
        />
        <View style={[styles.now, { width: `${now}%`, backgroundColor: p.ink }]} />
      </View>
      <Text style={[styles.small, { color: p.mute }]}>
        ihtiyaç {format(need.min)}–{format(need.max)} kcal
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  page: { padding: 16, gap: 16, paddingBottom: 32 },
  fill: { flex: 1 },
  body: { fontSize: 15, lineHeight: 21 },
  small: { fontSize: 13, lineHeight: 18 },
  bold: { fontWeight: '700' },
  right: { textAlign: 'right' },
  big: { fontSize: 26, fontWeight: '800' },
  heading: { fontSize: 18, fontWeight: '800' },
  label: { borderWidth: 2, borderRadius: 4, padding: 12, gap: 10 },
  labelTitle: { fontSize: 24, fontWeight: '900' },
  serving: { flexDirection: 'row', justifyContent: 'space-between', borderBottomWidth: 6, paddingBottom: 4 },
  energy: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  list: { gap: 10 },
  gap: { borderWidth: 1.5, borderRadius: 10, padding: 12, gap: 10 },
  gapTop: { flexDirection: 'row', gap: 10, alignItems: 'flex-start' },
  gapName: { fontSize: 17, fontWeight: '800' },
  gapPercent: { fontSize: 20, fontWeight: '800' },
  food: { gap: 4 },
  gauge: { gap: 8 },
  gaugeKcal: { fontSize: 36, fontWeight: '900' },
  unit: { fontSize: 16, fontWeight: '600' },
  track: { height: 24, borderRadius: 6, overflow: 'hidden' },
  need: { position: 'absolute', top: 0, bottom: 0, borderWidth: 2 },
  now: { position: 'absolute', left: 0, top: 8, bottom: 8, borderRadius: 4 },
});
