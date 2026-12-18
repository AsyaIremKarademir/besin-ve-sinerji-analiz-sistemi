import { type ReactNode, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { Macro, NutrientRow } from '@/api/types';
import { type Palette, usePalette } from '@/theme';

export function format(value: number, digits = 0): string {
  return value.toLocaleString('tr-TR', { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

export function Meter({ percent, color }: { percent: number | null; color?: string }) {
  const p = usePalette();
  const width = percent === null ? 0 : Math.max(0, Math.min(percent, 100));
  return (
    <View style={[styles.meter, { backgroundColor: p.track }]}>
      <View style={{ width: `${width}%`, height: '100%', backgroundColor: color ?? p.ink }} />
    </View>
  );
}

export function toneColor(p: Palette, tone: string): string {
  if (tone === 'warn') return p.lentil;
  if (tone === 'full' || tone === 'good') return p.leaf;
  return p.ink;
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
      <Meter percent={row.missing ? null : row.percent} color={toneColor(p, row.tone)} />
    </View>
  );
}

const MACRO_COLORS: Record<string, keyof Palette> = { protein: 'lentil', carbohydrate: 'peel', fat: 'leaf' };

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
    <View style={[styles.expander, { borderColor: p.rule }]}>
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
  row: { gap: 5 },
  rowTop: { flexDirection: 'row', alignItems: 'baseline', gap: 8 },
  rowName: { flex: 1, fontSize: 15, fontWeight: '600' },
  rowValue: { fontSize: 14 },
  rowPercent: { width: 48, textAlign: 'right', fontSize: 14, fontWeight: '700' },
  macros: { gap: 8 },
  macroBar: { flexDirection: 'row', height: 12, borderRadius: 6, overflow: 'hidden' },
  macroNames: { flexDirection: 'row', flexWrap: 'wrap', gap: 12 },
  macroName: { borderLeftWidth: 4, paddingLeft: 6 },
  small: { fontSize: 13, lineHeight: 18 },
  bold: { fontWeight: '700' },
  expander: { borderWidth: 1.5, borderRadius: 8 },
  expanderHead: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 12 },
  expanderTitle: { fontSize: 15, fontWeight: '700' },
  expanderBody: { paddingHorizontal: 12, paddingBottom: 12, gap: 10 },
  subTitle: { gap: 2 },
  subTitleText: { fontSize: 16, fontWeight: '800' },
});
