import type { ReactNode } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { usePalette } from '@/theme';

function inline(text: string, key: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|(?<![\w*])_[^_]+_(?![\w])|(?<![\w*])\*[^*\s][^*]*\*(?![\w*]))/g);
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
      return (
        <Text key={`${key}-${i}`} style={styles.bold}>
          {part.slice(2, -2)}
        </Text>
      );
    if ((part.startsWith('_') && part.endsWith('_')) || (part.startsWith('*') && part.endsWith('*')))
      return part.length > 2 ? (
        <Text key={`${key}-${i}`} style={styles.italic}>
          {part.slice(1, -1)}
        </Text>
      ) : (
        part
      );
    return part;
  });
}

export function Markdown({ text, size = 16 }: { text: string; size?: number }) {
  const p = usePalette();
  const blocks = text.trim().split(/\n\s*\n/);
  const base = { color: p.ink, fontSize: size, lineHeight: size * 1.45 };
  return (
    <View style={styles.wrap}>
      {blocks.map((block, b) => (
        <View key={b} style={styles.block}>
          {block.split('\n').map((raw, l) => {
            const line = raw.trimEnd();
            const key = `${b}-${l}`;
            const bullet = /^\s*[-*•]\s+(.*)$/.exec(line);
            const numbered = /^\s*(\d+)[.)]\s+(.*)$/.exec(line);
            const heading = /^#{1,6}\s+(.*)$/.exec(line);
            if (heading)
              return (
                <Text key={key} style={[base, styles.bold]}>
                  {inline(heading[1], key)}
                </Text>
              );
            if (bullet || numbered)
              return (
                <View key={key} style={styles.item}>
                  <Text style={base}>{bullet ? '•' : `${numbered![1]}.`}</Text>
                  <Text style={[base, styles.itemText]}>{inline(bullet ? bullet[1] : numbered![2], key)}</Text>
                </View>
              );
            return line ? (
              <Text key={key} style={base}>
                {inline(line, key)}
              </Text>
            ) : null;
          })}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: 10 },
  block: { gap: 4 },
  item: { flexDirection: 'row', gap: 8, paddingLeft: 4 },
  itemText: { flex: 1 },
  bold: { fontWeight: '700' },
  italic: { fontStyle: 'italic' },
});
