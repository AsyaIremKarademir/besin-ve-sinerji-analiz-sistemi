import { StyleSheet, Text, View } from 'react-native';

import { useChat } from '@/api/chat-context';
import type { MealLogData, MealSlot } from '@/api/types';
import { usePalette } from '@/theme';

import { format, Panel } from './bits';

export function SlotFoods({ slot }: { slot: MealSlot }) {
  const p = usePalette();
  return (
    <View style={styles.slot}>
      <View style={styles.line}>
        <Text style={[styles.name, { color: slot.meal_count ? p.ink : p.mute }]}>{slot.name}</Text>
        {slot.meal_count ? (
          <Text style={[styles.small, styles.bold, { color: p.cyan }]}>{format(slot.kcal)} kcal</Text>
        ) : null}
      </View>
      {slot.foods.length ? (
        slot.foods.map((food, i) => (
          <View key={`${food.name}-${i}`} style={styles.line}>
            <Text style={[styles.food, { color: p.ink }]}>{food.name}</Text>
            {food.grams !== null ? (
              <Text style={[styles.small, { color: p.mute }]}>{format(food.grams)} g</Text>
            ) : null}
          </View>
        ))
      ) : (
        <Text style={[styles.small, { color: p.mute }]}>Henüz eklenmedi</Text>
      )}
    </View>
  );
}

export function MealLog({ log }: { log: MealLogData }) {
  const p = usePalette();
  const { save } = useChat();
  return (
    <Panel title="Öğünlerim" left="Bugün" right={log.meal_count ? `${log.meal_count} öğün` : 'Henüz öğün yok'}>
      <View style={styles.line}>
        <Text style={[styles.name, { color: p.ink }]}>Toplam</Text>
        <Text style={[styles.total, { color: p.ink }]}>
          {format(log.kcal)}
          <Text style={[styles.small, { color: p.mute }]}> kcal</Text>
        </Text>
      </View>
      {log.slots.map((slot) => (
        <View key={slot.code} style={[styles.divider, { borderTopColor: p.rule }]}>
          <SlotFoods slot={slot} />
        </View>
      ))}
      {log.has_unsaved || !save ? (
        <Text style={[styles.small, { color: p.mute }]}>
          {log.has_unsaved ? 'Kaydedilmeyen öğünler yalnızca geçici olarak burada görünür. ' : ''}
          Öğünlerinin haftalık listede kalması için Öğün sekmesindeki “Analizleri geçmişe kaydet” seçeneği açık
          olmalı.
        </Text>
      ) : null}
    </Panel>
  );
}

const styles = StyleSheet.create({
  slot: { gap: 4 },
  line: { flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', gap: 10 },
  name: { fontSize: 15, fontWeight: '700' },
  food: { flex: 1, fontSize: 14, lineHeight: 20 },
  small: { fontSize: 13, lineHeight: 18 },
  bold: { fontWeight: '700' },
  total: { fontSize: 26, fontWeight: '800' },
  divider: { borderTopWidth: 1, paddingTop: 9 },
});
