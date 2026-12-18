import type { ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, type TextInputProps, View } from 'react-native';

import { usePalette } from './theme';

export function Button({
  title,
  onPress,
  busy = false,
  kind = 'primary',
}: {
  title: string;
  onPress: () => void;
  busy?: boolean;
  kind?: 'primary' | 'secondary';
}) {
  const p = usePalette();
  const primary = kind === 'primary';
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: busy, busy }}
      disabled={busy}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        primary ? { backgroundColor: p.lentil } : { borderColor: p.ink, borderWidth: 1.5 },
        (pressed || busy) && { opacity: 0.7 },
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
        style={[styles.input, { color: p.ink, borderColor: p.rule, backgroundColor: p.ground }]}
        {...props}
      />
      {hint ? <Text style={[styles.hint, { color: p.mute }]}>{hint}</Text> : null}
    </View>
  );
}

export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: 'info' | 'error' | 'good' }) {
  const p = usePalette();
  const color = tone === 'error' ? p.warn : tone === 'good' ? p.leaf : p.rule;
  return (
    <View accessibilityLiveRegion="polite" style={[styles.notice, { borderLeftColor: color, backgroundColor: p.pith }]}>
      <Text style={[styles.noticeText, { color: p.ink }]}>{children}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  button: { minHeight: 48, borderRadius: 8, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 18 },
  buttonText: { fontSize: 16, fontWeight: '700' },
  field: { gap: 6 },
  label: { fontSize: 15, fontWeight: '600' },
  input: { minHeight: 48, borderWidth: 1.5, borderRadius: 8, paddingHorizontal: 12, fontSize: 16 },
  hint: { fontSize: 13, lineHeight: 18 },
  notice: { borderLeftWidth: 4, borderRadius: 6, padding: 12 },
  noticeText: { fontSize: 15, lineHeight: 21 },
});
