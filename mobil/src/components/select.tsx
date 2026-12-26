import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { Keyboard, Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { usePalette } from '@/theme';
import { Button } from '@/ui';

export type SelectOption = { code: string; name: string; detail?: string };

export function Select({
  label,
  hint,
  options,
  selected,
  onPick,
  multiple = false,
}: {
  label: string;
  hint?: string;
  options: SelectOption[];
  selected: string[];
  onPick: (code: string) => void;
  multiple?: boolean;
}) {
  const p = usePalette();
  const [open, setOpen] = useState(false);
  const chosen = options
    .filter((o) => selected.includes(o.code))
    .map((o) => o.name)
    .join(', ');

  const show = () => {
    Keyboard.dismiss();
    setOpen(true);
  };
  const pick = (code: string) => {
    onPick(code);
    if (!multiple) setOpen(false);
  };

  return (
    <View style={styles.field}>
      <View style={styles.line}>
        <Text style={[styles.label, { color: p.ink }]}>{label}:</Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${label}: ${chosen || 'seçilmedi'}`}
          accessibilityHint="Seçenekleri açar"
          accessibilityState={{ expanded: open }}
          onPress={show}
          style={[styles.box, { borderColor: open ? p.violet : p.rule, backgroundColor: p.card }]}>
          <Text style={[styles.value, { color: chosen ? p.ink : p.mute }]}>{chosen || 'Seç'}</Text>
          <Ionicons name="chevron-down" size={18} color={p.mute} />
        </Pressable>
      </View>
      {hint ? <Text style={[styles.hint, { color: p.mute }]}>{hint}</Text> : null}
      <Modal
        visible={open}
        transparent
        animationType="slide"
        statusBarTranslucent
        navigationBarTranslucent
        onRequestClose={() => setOpen(false)}>
        <Sheet
          label={label}
          options={options}
          selected={selected}
          multiple={multiple}
          onPick={pick}
          onClose={() => setOpen(false)}
        />
      </Modal>
    </View>
  );
}

function Sheet({
  label,
  options,
  selected,
  multiple,
  onPick,
  onClose,
}: {
  label: string;
  options: SelectOption[];
  selected: string[];
  multiple: boolean;
  onPick: (code: string) => void;
  onClose: () => void;
}) {
  const p = usePalette();
  const { bottom } = useSafeAreaInsets();
  return (
    <View style={styles.screen}>
      <Pressable accessibilityRole="button" accessibilityLabel="Listeyi kapat" onPress={onClose} style={styles.away} />
      <View style={[styles.sheet, { backgroundColor: p.card, borderColor: p.rule, paddingBottom: bottom + 16 }]}>
        <Text accessibilityRole="header" style={[styles.title, { color: p.ink }]}>
          {label}
        </Text>
        <ScrollView style={styles.list}>
          {options.map(({ code, name, detail }) => {
            const on = selected.includes(code);
            const icon = multiple ? (on ? 'checkbox' : 'square-outline') : on ? 'radio-button-on' : 'radio-button-off';
            return (
              <Pressable
                key={code}
                accessibilityRole={multiple ? 'checkbox' : 'radio'}
                accessibilityState={{ checked: on }}
                onPress={() => onPick(code)}
                style={({ pressed }) => [styles.option, { borderBottomColor: p.rule, opacity: pressed ? 0.6 : 1 }]}>
                <Ionicons name={icon} size={22} color={on ? p.violet : p.mute} />
                <View style={styles.names}>
                  <Text style={[styles.name, { color: p.ink }]}>{name}</Text>
                  {detail ? <Text style={[styles.hint, { color: p.mute }]}>{detail}</Text> : null}
                </View>
              </Pressable>
            );
          })}
        </ScrollView>
        {multiple ? <Button title="Tamam" onPress={onClose} /> : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  field: { gap: 6 },
  line: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  label: { width: '36%', fontSize: 15, lineHeight: 20, fontWeight: '700' },
  box: {
    flex: 1,
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    borderWidth: 1.5,
    borderRadius: 14,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  value: { flex: 1, fontSize: 15, lineHeight: 21 },
  hint: { fontSize: 13, lineHeight: 18 },
  screen: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(4,6,16,0.7)' },
  away: { flex: 1, minHeight: 80 },
  sheet: {
    flexShrink: 1,
    borderWidth: 1,
    borderBottomWidth: 0,
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    paddingHorizontal: 20,
    paddingTop: 18,
    gap: 12,
  },
  title: { fontSize: 18, fontWeight: '800' },
  list: { flexGrow: 0 },
  option: {
    minHeight: 50,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 10,
    borderBottomWidth: 1,
  },
  names: { flex: 1 },
  name: { fontSize: 16, lineHeight: 22, fontWeight: '600' },
});
