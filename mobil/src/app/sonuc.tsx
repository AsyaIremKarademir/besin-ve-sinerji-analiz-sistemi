import { useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Linking, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { checkLabel, errorText, explainLabel } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import type { Finding, LabelResult } from '@/api/types';
import { profileName } from '@/profile-form';
import { type Palette, usePalette } from '@/theme';
import { Disclaimer } from '@/components/disclaimer';
import { Button, Notice } from '@/ui';

const STATUS_ORDER = ['unsuitable', 'caution', 'unknown', 'explained', 'unspecified', 'ok'];
const COLLAPSED = new Set(['ok']);

function statusColor(p: Palette, status: string): string {
  if (status === 'unsuitable') return p.rose;
  if (status === 'caution') return p.amber;
  if (status === 'ok') return p.leaf;
  if (status === 'explained') return p.violet;
  return p.mute;
}

type Loaded = { key: string; result?: LabelResult; error?: string };

export default function ResultScreen() {
  const p = usePalette();
  const { connection } = useConnection();
  const { profile } = useProfiles();
  const { text } = useLocalSearchParams<{ text: string }>();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const key = `${profile?.id}:${text}`;

  useEffect(() => {
    if (!connection || !profile || !text) return;
    let live = true;
    checkLabel(connection, profile.id, text).then(
      (result) => live && setLoaded({ key, result }),
      (e) => live && setLoaded({ key, error: errorText(e) }),
    );
    return () => {
      live = false;
    };
  }, [connection, profile, text, key]);

  if (!profile) {
    return (
      <View style={styles.page}>
        <Notice tone="error">Önce bir profil seç.</Notice>
      </View>
    );
  }
  if (!loaded || loaded.key !== key) return <ActivityIndicator style={styles.fill} color={p.ink} />;
  if (loaded.error || !loaded.result) {
    return (
      <View style={styles.page}>
        <Notice tone="error">{loaded.error}</Notice>
      </View>
    );
  }

  return (
    <Result
      result={loaded.result}
      name={profileName(profile)}
      onExplained={(result) => setLoaded({ key, result })}
      explain={() => explainLabel(connection!, profile.id, text)}
    />
  );
}

function Result({
  result,
  name,
  explain,
  onExplained,
}: {
  result: LabelResult;
  name: string;
  explain: () => Promise<LabelResult>;
  onExplained: (result: LabelResult) => void;
}) {
  const p = usePalette();
  const color = statusColor(p, result.verdict);
  const groups = STATUS_ORDER.map((status) => ({
    status,
    items: result.findings.filter((f) => f.status === status),
  })).filter((g) => g.items.length);

  return (
    <ScrollView contentContainerStyle={styles.page}>
      <View style={[styles.verdict, { borderColor: color, backgroundColor: p.pith }]}>
        <Text style={[styles.caption, { color: p.mute }]}>{name} için</Text>
        <Text accessibilityRole="header" style={[styles.verdictTitle, { color }]}>
          {result.verdict_label}
        </Text>
        <Text style={[styles.body, { color: p.ink }]}>{result.verdict_text}</Text>
        {['unsuitable', 'caution'].includes(result.verdict) && result.unknown_count ? (
          <Text style={[styles.body, { color: p.ink }]}>
            Ayrıca {result.unknown_count} içerik hakkında bilgimiz yok.
          </Text>
        ) : null}
        {result.unchecked_nutrients.length ? (
          <Text style={[styles.body, { color: p.ink }]}>
            Paketteki besin tablosundan şunlara da bak: {result.unchecked_nutrients.join(', ')}.
          </Text>
        ) : null}
      </View>

      {!result.personalized ? (
        <Notice>
          Profilinde hastalık veya alerji seçili değil. İçeriklerin ne olduğunu görürsün ama sana özel uyarı çıkmaz.
        </Notice>
      ) : null}
      {result.note_conditions.length ? (
        <Notice>
          Sağlık notunda şu durumlar geçiyor olabilir: {result.note_conditions.join(', ')}. Uyarı almak için profilde
          listeden seç.
        </Notice>
      ) : null}

      {result.unasked.length ? <Explain terms={result.unasked} explain={explain} onExplained={onExplained} /> : null}

      {groups.map((g) => (
        <Group key={g.status} status={g.status} items={g.items} />
      ))}

      {result.sources.length ? <Sources sources={result.sources} /> : null}
      <Text style={[styles.small, { color: p.mute }]}>{result.safety_note}</Text>
      <Disclaimer />
    </ScrollView>
  );
}

function Explain({
  terms,
  explain,
  onExplained,
}: {
  terms: string[];
  explain: () => Promise<LabelResult>;
  onExplained: (result: LabelResult) => void;
}) {
  const p = usePalette();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ask = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await explain();
      if (result.unasked.length === terms.length) setError('Yapay zekâdan bir açıklama gelmedi.');
      onExplained(result);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={[styles.box, { borderColor: p.rule }]}>
      <Text style={[styles.groupTitle, { color: p.ink }]}>Listemizde olmayan içerikler</Text>
      <Text style={[styles.body, { color: p.ink }]}>{terms.join(', ')}</Text>
      <Button title="Yapay zekâya sor" kind="secondary" busy={busy} onPress={ask} />
      {error ? <Notice tone="error">{error}</Notice> : null}
      <Text style={[styles.small, { color: p.mute }]}>
        Yalnızca bu adlar Google Gemini’ye gönderilir; hastalık ve alerji bilgin gönderilmez. Günlük haktan 1 tane
        harcar. Yapay zekânın açıklaması doğrulanmamıştır ve bir uyarıyı kaldırmaz.
      </Text>
    </View>
  );
}

function Group({ status, items }: { status: string; items: Finding[] }) {
  const p = usePalette();
  const [open, setOpen] = useState(!COLLAPSED.has(status));
  const color = statusColor(p, status);
  return (
    <View style={styles.group}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen((o) => !o)}
        style={[styles.groupHead, { borderBottomColor: color }]}>
        <Text style={[styles.groupTitle, { color }]}>
          {open ? '▾' : '▸'} {items[0].status_label}
        </Text>
        <Text style={[styles.small, { color: p.mute }]}>{items.length} içerik</Text>
      </Pressable>
      {open ? items.map((f, i) => <Item key={`${f.name}-${i}`} finding={f} color={color} />) : null}
    </View>
  );
}

function Item({ finding, color }: { finding: Finding; color: string }) {
  const p = usePalette();
  return (
    <View style={[styles.item, { borderLeftColor: color, backgroundColor: p.card }]}>
      <Text style={[styles.itemName, { color: p.ink }]}>
        {finding.name}
        {finding.trace ? <Text style={[styles.small, { color: p.mute }]}> · eser miktarda</Text> : null}
      </Text>
      <Text style={[styles.body, { color: p.ink }]}>{finding.description}</Text>
      {finding.reasons.map((r, i) => (
        <Text
          key={i}
          style={[styles.reason, { color: statusColor(p, r.severity === 'high' ? 'unsuitable' : 'caution') }]}>
          {r.message}
          {r.source_ids.length ? <Text style={{ color: p.mute }}> (kaynak {r.source_ids.join(', ')})</Text> : null}
        </Text>
      ))}
      {finding.explained_by_ai ? (
        <Text style={[styles.small, { color: p.mute }]}>Yapay zekâ açıklaması, doğrulanmadı.</Text>
      ) : null}
    </View>
  );
}

function Sources({ sources }: { sources: LabelResult['sources'] }) {
  const p = usePalette();
  const [open, setOpen] = useState(false);
  return (
    <View style={styles.group}>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen((o) => !o)}
        style={[styles.groupHead, { borderBottomColor: p.rule }]}>
        <Text style={[styles.groupTitle, { color: p.ink }]}>{open ? '▾' : '▸'} Kaynaklar</Text>
        <Text style={[styles.small, { color: p.mute }]}>{sources.length} kaynak</Text>
      </Pressable>
      {open
        ? sources.map((s) => (
            <Text
              key={s.id}
              accessibilityRole={s.url ? 'link' : 'text'}
              onPress={s.url ? () => Linking.openURL(s.url!) : undefined}
              style={[styles.small, { color: s.url ? p.ink : p.mute }, s.url ? styles.link : null]}>
              {s.citation}
            </Text>
          ))
        : null}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  page: { padding: 20, gap: 16, paddingBottom: 40 },
  verdict: { borderWidth: 2, borderLeftWidth: 8, borderRadius: 18, padding: 16, gap: 6 },
  caption: { fontSize: 13, fontWeight: '600' },
  verdictTitle: { fontSize: 26, fontWeight: '800' },
  body: { fontSize: 16, lineHeight: 23 },
  small: { fontSize: 13, lineHeight: 18 },
  box: { borderWidth: 1, borderRadius: 18, padding: 14, gap: 10 },
  group: { gap: 10 },
  groupHead: {
    minHeight: 44,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    borderBottomWidth: 2,
    paddingBottom: 6,
  },
  groupTitle: { fontSize: 18, fontWeight: '800' },
  item: { borderLeftWidth: 4, borderRadius: 12, padding: 12, gap: 6 },
  itemName: { fontSize: 17, fontWeight: '700' },
  reason: { fontSize: 15, lineHeight: 21, fontWeight: '600' },
  link: { textDecorationLine: 'underline' },
});
