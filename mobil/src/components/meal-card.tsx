import { StyleSheet, Text, View } from 'react-native';

import type { MealCardData, Pair } from '@/api/types';
import { FILL, usePalette } from '@/theme';

import { format, MacroBar, Meter, NutrientLine, Ring, SubTitle } from './bits';

export function MealCard({ card }: { card: MealCardData }) {
  const p = usePalette();
  const share =
    card.percent_of_need !== null ? `, günlük ihtiyacının yaklaşık %${format(card.percent_of_need)} kadarı` : '';
  return (
    <View style={[styles.card, { borderColor: p.rule, backgroundColor: p.card, backgroundImage: FILL.card }]}>
      <View style={styles.head}>
        <View style={styles.headText}>
          <Text style={[styles.title, { color: p.ink }]}>{card.meal_time}</Text>
          <Text style={[styles.small, { color: p.mute }]}>
            {card.food_count} gıda, {format(card.total_g)} g{share}
          </Text>
        </View>
        {card.percent_of_need !== null ? <Ring percent={card.percent_of_need} /> : null}
        {card.kcal !== null ? (
          <Text style={[styles.kcal, { color: p.ink }]}>
            {format(card.kcal)}
            <Text style={styles.kcalUnit}> kcal</Text>
          </Text>
        ) : null}
      </View>

      {card.alerts.length ? (
        <View style={[styles.alert, { borderColor: p.rose, backgroundColor: '#5c1a40', backgroundImage: FILL.alert }]}>
          <Text style={[styles.boxTitle, styles.white]}>Dikkat</Text>
          {card.alerts.map((a, i) => (
            <Text key={i} style={[styles.body, styles.white]}>
              {a}
            </Text>
          ))}
        </View>
      ) : null}
      {card.hints.length ? (
        <View style={[styles.hint, { backgroundColor: p.pith, borderLeftColor: p.blue }]}>
          <Text style={[styles.boxTitle, { color: p.ink }]}>Göz önünde bulundur</Text>
          {card.hints.map((h, i) => (
            <Text key={i} style={[styles.body, { color: p.ink }]}>
              {h}
            </Text>
          ))}
        </View>
      ) : null}

      <View style={styles.list}>
        {card.foods.map((f, i) => (
          <View key={`${f.name}-${i}`} style={styles.food}>
            <View style={styles.foodTop}>
              <Text style={[styles.foodName, { color: p.ink }]}>{f.name}</Text>
              <Text style={[styles.small, { color: p.mute }]}>
                {f.estimated ? '≈ ' : ''}
                {format(f.grams)} g
              </Text>
              {f.kcal !== null || f.share !== null ? (
                <Text style={[styles.foodKcal, { color: p.ink }]}>
                  {f.kcal === null ? 'veri yok' : `${format(f.kcal)} kcal`}
                </Text>
              ) : null}
            </View>
            {f.share !== null ? <Meter percent={f.share} fill={FILL.food} /> : null}
          </View>
        ))}
      </View>

      <MacroBar macros={card.macros} />

      {card.top.length ? (
        <View style={styles.list}>
          <SubTitle note="günlük hedefe göre">En çok katkı sağladığı besin ögeleri</SubTitle>
          {card.top.map((row) => (
            <NutrientLine key={row.name} row={row} />
          ))}
          {card.partial ? (
            <Text style={[styles.small, { color: p.mute }]}>
              * Bazı gıdalarda veri eksik, gerçek değer daha yüksek olabilir.
            </Text>
          ) : null}
        </View>
      ) : null}

      {card.pairs.length ? (
        <View style={styles.list}>
          <SubTitle>Tabağındaki eşleşmeler</SubTitle>
          {card.pairs.map((pair, i) => (
            <PairView key={i} pair={pair} />
          ))}
        </View>
      ) : null}

      {card.context.length ? (
        <View style={styles.list}>
          <SubTitle>Profiline özel</SubTitle>
          {card.context.map((c, i) => (
            <Text key={i} style={[styles.body, { color: p.ink }]}>
              {c}
            </Text>
          ))}
        </View>
      ) : null}
    </View>
  );
}

function PairView({ pair }: { pair: Pair }) {
  const p = usePalette();
  const color = pair.direction === 'supportive' ? p.cyan : p.warn;
  return (
    <View style={[styles.pair, { borderColor: p.rule, borderLeftColor: color, backgroundColor: p.card }]}>
      <View style={styles.ends}>
        <View style={styles.end}>
          <Text style={[styles.endMain, { color: p.ink }]}>{pair.first.main}</Text>
          <Text style={[styles.small, { color: p.mute }]}>{pair.first.note}</Text>
        </View>
        <Text style={[styles.link, { color }]}>{pair.link} →</Text>
        <View style={styles.end}>
          <Text style={[styles.endMain, { color: p.ink }]}>{pair.second.main}</Text>
          <Text style={[styles.small, { color: p.mute }]}>{pair.second.note}</Text>
        </View>
      </View>
      <Text style={[styles.body, { color: p.ink }]}>
        {pair.text}{' '}
        <Text style={[styles.small, { color: p.mute }]}>
          {pair.evidence}, kaynak {pair.source_ids.join(', ')}
        </Text>
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderWidth: 1, borderRadius: 20, padding: 16, gap: 14 },
  head: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  headText: { flex: 1, gap: 2 },
  title: { fontSize: 20, fontWeight: '800' },
  kcal: { fontSize: 26, fontWeight: '800' },
  kcalUnit: { fontSize: 14, fontWeight: '600' },
  small: { fontSize: 13, lineHeight: 18 },
  body: { fontSize: 15, lineHeight: 21 },
  white: { color: '#ffffff' },
  alert: { borderWidth: 1, borderRadius: 14, padding: 12, gap: 4 },
  hint: { borderLeftWidth: 4, borderRadius: 12, padding: 12, gap: 4 },
  boxTitle: { fontSize: 15, fontWeight: '800' },
  list: { gap: 10 },
  food: { gap: 5 },
  foodTop: { flexDirection: 'row', alignItems: 'baseline', gap: 8 },
  foodName: { flex: 1, fontSize: 15, fontWeight: '600' },
  foodKcal: { fontSize: 14, fontWeight: '700' },
  pair: { borderWidth: 1, borderLeftWidth: 3, borderRadius: 14, padding: 12, gap: 8 },
  ends: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  end: { flex: 1 },
  endMain: { fontSize: 15, fontWeight: '700' },
  link: { fontSize: 13, fontWeight: '800' },
});
