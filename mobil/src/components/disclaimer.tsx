import { StyleSheet, Text } from 'react-native';

import { useProfiles } from '@/api/profile-context';
import { usePalette } from '@/theme';

export function Disclaimer() {
  const p = usePalette();
  const { options } = useProfiles();
  if (!options?.disclaimer) return null;
  return <Text style={[styles.text, { color: p.mute, borderTopColor: p.rule }]}>{options.disclaimer}</Text>;
}

const styles = StyleSheet.create({ text: { fontSize: 13, lineHeight: 18, borderTopWidth: 1, paddingTop: 12 } });
