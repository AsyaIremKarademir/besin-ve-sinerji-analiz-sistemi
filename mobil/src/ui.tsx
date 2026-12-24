import type { ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, type TextInputProps, View } from 'react-native';

import { FILL, usePalette } from './theme';

export function Button({
  title,
  onPress,
  busy = false,
  kind = 'primary',
  disabled = false,
}: {
  title: string;
  onPress: () => void;
  busy?: boolean;
  kind?: 'primary' | 'secondary';
  disabled?: boolean;
}) {
  const p = usePalette();
  const primary = kind === 'primary';
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: busy || disabled, busy }}
      disabled={busy || disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        primary
          ? { backgroundColor: p.accent, backgroundImage: FILL.button }
          : { borderColor: p.violet, borderWidth: 1.5 },
        (pressed || busy) && { opacity: 0.7 },
        disabled && { opacity: 0.4 },
      ]}>
      {busy ? (
        <ActivityIndicator color={primary ? '#ffffff' : p.ink} />
      ) : (
        <Text style={[styles.buttonText, { color: primary ? '#ffffff' : p.ink }]}>{title}</Text>
      )}
    </Pressable>
  );
}

export function Field({ label, hint, ...props }: TextInputProps & { label: string; hint?: string }) {
  const p = usePalette();
  return (
    <View style={styles.field}>
      <Text style={[styles.label, { color: p.ink }]}>{label}</Text>
      <TextInput
        placeholderTextColor={p.mute}
        style={[styles.input, { color: p.ink, borderColor: p.rule, backgroundColor: p.card }]}
        {...props}
      />
      {hint ? <Text style={[styles.hint, { color: p.mute }]}>{hint}</Text> : null}
    </View>
  );
}

export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: 'info' | 'error' | 'good' }) {
  const p = usePalette();
  const color = tone === 'error' ? p.rose : tone === 'good' ? p.leaf : p.violet;
  return (
    <View accessibilityLiveRegion="polite" style={[styles.notice, { borderLeftColor: color, backgroundColor: p.pith }]}>
      <Text style={[styles.noticeText, { color: p.ink }]}>{children}</Text>
    </View>
  );
}

export type ChipOption = { code: string; name: string; detail?: string };

export function Chips({
  options,
  selected,
  onToggle,
  label,
}: {
  options: ChipOption[];
  selected: string[];
  onToggle: (code: string) => void;
  label: string;
}) {
  const p = usePalette();
  return (
    <View accessibilityLabel={label} style={styles.chips}>
      {options.map((o) => {
        const on = selected.includes(o.code);
        return (
          <Pressable
            key={o.code}
            accessibilityRole="checkbox"
            accessibilityState={{ checked: on }}
            accessibilityHint={o.detail}
            onPress={() => onToggle(o.code)}
            style={[styles.chip, { borderColor: on ? p.violet : p.rule, backgroundColor: on ? p.accent : p.card }]}>
            <Text style={[styles.chipText, { color: on ? p.onAccent : p.ink }]}>
              {on ? '✓ ' : ''}
              {o.name}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Choice({
  options,
  value,
  onChange,
  label,
}: {
  options: ChipOption[];
  value: string;
  onChange: (code: string) => void;
  label: string;
}) {
  const p = usePalette();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel={label} style={styles.chips}>
      {options.map((o) => {
        const on = o.code === value;
        return (
          <Pressable
            key={o.code}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            onPress={() => onChange(o.code)}
            style={[
              styles.chip,
              o.detail ? styles.wideChip : null,
              { borderColor: on ? p.violet : p.rule, backgroundColor: on ? p.accent : p.card },
            ]}>
            <Text style={[styles.chipText, { color: on ? p.onAccent : p.ink }]}>{o.name}</Text>
            {o.detail ? <Text style={[styles.chipDetail, { color: on ? p.onAccent : p.mute }]}>{o.detail}</Text> : null}
          </Pressable>
        );
      })}
    </View>
  );
}

export function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  const p = usePalette();
  return (
    <View style={styles.section}>
      <Text accessibilityRole="header" style={[styles.sectionTitle, { color: p.ink }]}>
        {title}
      </Text>
      {hint ? <Text style={[styles.hint, { color: p.mute }]}>{hint}</Text> : null}
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    minHeight: 44,
    borderWidth: 1.5,
    borderRadius: 22,
    paddingHorizontal: 14,
    paddingVertical: 10,
    justifyContent: 'center',
  },
  wideChip: { width: '100%', borderRadius: 10 },
  chipText: { fontSize: 15, fontWeight: '600' },
  chipDetail: { fontSize: 13, marginTop: 2 },
  section: { gap: 10 },
  sectionTitle: { fontSize: 18, fontWeight: '800' },
  button: { minHeight: 48, borderRadius: 14, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 18 },
  buttonText: { fontSize: 16, fontWeight: '700' },
  field: { gap: 6 },
  label: { fontSize: 15, fontWeight: '600' },
  input: { minHeight: 48, borderWidth: 1.5, borderRadius: 14, paddingHorizontal: 12, fontSize: 16 },
  hint: { fontSize: 13, lineHeight: 18 },
  notice: { borderLeftWidth: 4, borderRadius: 12, padding: 12 },
  noticeText: { fontSize: 15, lineHeight: 21 },
});
