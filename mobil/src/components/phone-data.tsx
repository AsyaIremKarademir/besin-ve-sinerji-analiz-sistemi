import { useEffect, useState } from 'react';
import { StyleSheet, Text } from 'react-native';

import { type CatalogSummary, catalogSummary } from '@/db/database';
import { usePalette } from '@/theme';
import { Notice } from '@/ui';

export function PhoneData() {
  const p = usePalette();
  const [summary, setSummary] = useState<CatalogSummary | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    catalogSummary().then(
      (value) => live && setSummary(value),
      (e) => {
        console.warn('Katalog okunamadı', String(e));
        if (live) setFailed(true);
      },
    );
    return () => {
      live = false;
    };
  }, []);

  if (failed) return <Notice tone="error">Telefondaki veriler okunamadı. Uygulamayı kapatıp yeniden aç.</Notice>;
  if (!summary) return null;
  return (
    <Text style={[styles.text, { color: p.mute }]}>
      Telefondaki veriler hazır: {summary.foods} gıda, {summary.ingredients} etiket maddesi, {summary.conditions} sağlık
      durumu, {summary.rules} kural.
    </Text>
  );
}

const styles = StyleSheet.create({ text: { fontSize: 14, lineHeight: 20 } });
