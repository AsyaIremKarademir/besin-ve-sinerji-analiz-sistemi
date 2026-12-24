import { type ReactNode, useId, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import Svg, { Circle, Defs, LinearGradient, Stop } from 'react-native-svg';

import type { Macro, NutrientRow } from '@/api/types';
import { FILL, type Palette, usePalette } from '@/theme';

export function format(value: number, digits = 0): string {
  return value.toLocaleString('tr-TR', { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

export function Meter({ percent, fill = FILL.normal }: { percent: number | null; fill?: string }) {
  const p = usePalette();
  const width = percent === null ? 0 : Math.max(0, Math.min(percent, 100));
  return (
    <View style={[styles.meter, { backgroundColor: p.track }]}>
      <View style={{ width: `${width}%`, height: '100%', borderRadius: 4, backgroundImage: fill }} />
    </View>
  );
}

export function toneFill(tone: string): string {
  if (tone === 'warn') return FILL.low;
  if (tone === 'full' || tone === 'good') return FILL.good;
  return FILL.normal;
}

const RADIUS = 26;
const AROUND = 2 * Math.PI * RADIUS;

export function Ring({ percent, color }: { percent: number; color?: string }) {
  const p = usePalette();
  const id = useId();
  const filled = Math.max(0, Math.min(percent, 100)) / 100;
  return (
    <View style={styles.ring}>
      <Svg width={60} height={60} viewBox="0 0 60 60" style={styles.ringTurn}>
        <Defs>
          <LinearGradient id={id} x1="0" y1="0" x2="1" y2="1">
            <Stop offset="0" stopColor={p.cyan} />
            <Stop offset="1" stopColor={p.violet} />
          </LinearGradient>
        </Defs>
        <Circle cx={30} cy={30} r={RADIUS} stroke={p.track} strokeWidth={6} fill="none" />
        {filled > 0 ? (
          <Circle
            cx={30}
            cy={30}
            r={RADIUS}
            stroke={`url(#${id})`}
            strokeWidth={6}
            strokeLinecap="round"
            strokeDasharray={[AROUND, AROUND]}
            strokeDashoffset={AROUND * (1 - filled)}
            fill="none"
          />
        ) : null}
      </Svg>
      <Text maxFontSizeMultiplier={1.2} style={[styles.ringText, { color: color ?? p.ink }]}>
        %{format(percent)}
      </Text>
    </View>
  );
}

export function Panel({
  title,
  left,
  right,
  children,
}: {
  title: string;
  left: string;
  right: string;
  children: ReactNode;
}) {
  const p = usePalette();
  return (
    <View style={[styles.panel, { borderColor: p.rule, backgroundColor: p.card, backgroundImage: FILL.card }]}>
      <Text accessibilityRole="header" style={[styles.panelTitle, { color: p.ink }]}>
        {title}
      </Text>
      <View style={[styles.serving, { borderColor: p.rule }]}>
        <Text style={[styles.small, styles.bold, { color: p.mute }]}>{left}</Text>
        <Text style={[styles.small, styles.bold, { color: p.cyan }]}>{right}</Text>
      </View>
      {children}
    </View>
  );
}

export function NutrientLine({ row }: { row: NutrientRow }) {
  const p = usePalette();
  return (
    <View style={styles.row} accessible accessibilityLabel={`${row.name} ${row.value} ${row.percent_text}`}>
      <View style={styles.rowTop}>
        <Text style={[styles.rowName, { color: row.missing ? p.mute : p.ink }]}>{row.name}</Text>
        <Text style={[styles.rowValue, { color: p.mute }]}>{row.value}</Text>
        <Text style={[styles.rowPercent, { color: p.ink }]}>{row.percent_text}</Text>
      </View>
      <Meter percent={row.missing ? null : row.percent} fill={toneFill(row.tone)} />
    </View>
  );
}

const MACRO_COLORS: Record<string, keyof Palette> = { protein: 'violet', carbohydrate: 'blue', fat: 'cyan' };

export function MacroBar({ macros, detailed = false }: { macros: Macro[]; detailed?: boolean }) {
  const p = usePalette();
  if (!macros.length) return null;
  return (
    <View style={styles.macros}>
      <View style={styles.macroBar}>
        {macros.map((m) => (
          <View key={m.code} style={{ flexGrow: m.percent, backgroundColor: p[MACRO_COLORS[m.code] ?? 'ink'] }} />
        ))}
      </View>
      <View style={styles.macroNames}>
        {macros.map((m) => (
          <View key={m.code} style={[styles.macroName, { borderLeftColor: p[MACRO_COLORS[m.code] ?? 'ink'] }]}>
            <Text style={[styles.small, styles.bold, { color: p.ink }]}>
              {m.name} %{format(m.percent)}
            </Text>
            {detailed && m.position ? <Text style={[styles.small, { color: p.mute }]}>{m.position}</Text> : null}
          </View>
        ))}
      </View>
    </View>
  );
}

export function Expander({
  title,
  children,
  initial = false,
}: {
  title: string;
  children: ReactNode;
  initial?: boolean;
}) {
  const p = usePalette();
  const [open, setOpen] = useState(initial);
  return (
    <View style={[styles.expander, { borderColor: p.rule, backgroundColor: p.card }]}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen((o) => !o)}
        style={styles.expanderHead}>
        <Text style={[styles.expanderTitle, { color: p.ink }]}>
          {open ? '▾' : '▸'} {title}
        </Text>
      </Pressable>
      {open ? <View style={styles.expanderBody}>{children}</View> : null}
    </View>
  );
}

export function SubTitle({ children, note }: { children: ReactNode; note?: string }) {
  const p = usePalette();
  return (
    <View style={styles.subTitle}>
      <Text accessibilityRole="header" style={[styles.subTitleText, { color: p.ink }]}>
        {children}
      </Text>
      {note ? <Text style={[styles.small, { color: p.mute }]}>{note}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  meter: { height: 8, borderRadius: 4, overflow: 'hidden' },
  ring: { width: 60, height: 60, alignItems: 'center', justifyContent: 'center' },
  ringTurn: { position: 'absolute', transform: [{ rotate: '-90deg' }] },
  ringText: { fontSize: 13, fontWeight: '800' },
  panel: { borderWidth: 1, borderRadius: 20, padding: 16, gap: 10 },
  panelTitle: { fontSize: 23, fontWeight: '800', letterSpacing: -0.5 },
  serving: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    borderTopWidth: 1,
    borderBottomWidth: 1,
    paddingVertical: 7,
  },
  row: { gap: 5 },
  rowTop: { flexDirection: 'row', alignItems: 'baseline', gap: 8 },
  rowName: { flex: 1, fontSize: 15, fontWeight: '600' },
  rowValue: { fontSize: 14 },
  rowPercent: { width: 48, textAlign: 'right', fontSize: 14, fontWeight: '700' },
  macros: { gap: 8 },
  macroBar: { flexDirection: 'row', gap: 3, height: 12, borderRadius: 6, overflow: 'hidden' },
  macroNames: { flexDirection: 'row', flexWrap: 'wrap', gap: 12 },
  macroName: { borderLeftWidth: 4, paddingLeft: 6 },
  small: { fontSize: 13, lineHeight: 18 },
  bold: { fontWeight: '700' },
  expander: { borderWidth: 1, borderRadius: 14 },
  expanderHead: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 12 },
  expanderTitle: { fontSize: 15, fontWeight: '700' },
  expanderBody: { paddingHorizontal: 12, paddingBottom: 12, gap: 10 },
  subTitle: { gap: 2 },
  subTitleText: { fontSize: 16, fontWeight: '800' },
});
