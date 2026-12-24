import { router } from 'expo-router';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';

import { useProfiles } from '@/api/profile-context';
import { profileName } from '@/profile-form';
import { FILL, usePalette } from '@/theme';
import { Button, Choice, Notice } from '@/ui';

export function ProfileCard() {
  const p = usePalette();
  const { options, profiles, profile, loading, error, reload, select } = useProfiles();

  if (loading) return <ActivityIndicator color={p.ink} />;
  if (error) {
    return (
      <View style={styles.card}>
        <Notice tone="error">{error}</Notice>
        <Button title="Tekrar dene" kind="secondary" onPress={reload} />
      </View>
    );
  }
  if (!profile || !options) {
    return (
      <View style={styles.card}>
        <Notice>Sana özel uyarılar için önce hastalık ve alerjilerini seçeceğin bir profil oluştur.</Notice>
        <Button title="Profil oluştur" onPress={() => router.push('/profil')} />
      </View>
    );
  }

  const conditions = options.conditions.filter((c) => profile.conditions.includes(c.code)).map((c) => c.name);
  const allergenName = (code: string) => options.allergens.find((a) => a.code === code)?.name ?? code;
  const allergies = profile.allergies.map(
    (a) => allergenName(a.allergen) + (a.kind === 'intolerance' ? ' (intolerans)' : ''),
  );
  if (profile.life_stage !== 'none') {
    const stage = options.life_stages.find((s) => s.code === profile.life_stage);
    if (stage) conditions.push(stage.name);
  }
  const diet =
    profile.diet_pattern !== 'omnivore'
      ? options.diet_patterns.find((d) => d.code === profile.diet_pattern)?.name
      : null;

  return (
    <View style={[styles.card, styles.box, { borderColor: p.rule, backgroundColor: p.card, backgroundImage: FILL.card }]}>
      <Text style={[styles.caption, { color: p.mute }]}>Kontrol edilecek profil</Text>
      <Text style={[styles.name, { color: p.ink }]}>{profileName(profile)}</Text>
      <Line label="Sağlık durumu" value={conditions.join(', ') || 'Seçilmedi'} />
      <Line label="Alerji ve intolerans" value={allergies.join(', ') || 'Seçilmedi'} />
      {diet ? <Line label="Beslenme" value={diet} /> : null}
      {!conditions.length && !profile.allergies.length ? (
        <Notice>Hastalık veya alerji seçili değil. İçeriklerin ne olduğunu görürsün ama sana özel uyarı çıkmaz.</Notice>
      ) : null}
      {profiles.length > 1 ? (
        <Choice
          label="Profil seç"
          options={profiles.map((item) => ({ code: String(item.id), name: profileName(item) }))}
          value={String(profile.id)}
          onChange={(id) => select(Number(id))}
        />
      ) : null}
      <View style={styles.actions}>
        <Button
          title="Profili düzenle"
          onPress={() => router.push({ pathname: '/profil', params: { id: String(profile.id) } })}
        />
        <Button title="Yeni profil ekle" kind="secondary" onPress={() => router.push('/profil')} />
      </View>
    </View>
  );
}

function Line({ label, value }: { label: string; value: string }) {
  const p = usePalette();
  return (
    <Text style={[styles.line, { color: p.ink }]}>
      <Text style={styles.bold}>{label}: </Text>
      {value}
    </Text>
  );
}

const styles = StyleSheet.create({
  card: { gap: 12 },
  box: { borderWidth: 1, borderRadius: 20, padding: 16 },
  caption: { fontSize: 13, fontWeight: '600' },
  name: { fontSize: 22, fontWeight: '800' },
  line: { fontSize: 15, lineHeight: 21 },
  bold: { fontWeight: '700' },
  actions: { gap: 10 },
});
