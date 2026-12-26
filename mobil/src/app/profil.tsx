import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Alert, KeyboardAvoidingView, ScrollView, StyleSheet, Text, View } from 'react-native';

import { errorText } from '@/api/client';
import { useProfiles } from '@/api/profile-context';
import type { Options } from '@/api/types';
import { Select } from '@/components/select';
import { emptyForm, type FormState, formFrom, toInput, toggle } from '@/profile-form';
import { usePalette } from '@/theme';
import { Button, Field, Notice, Section } from '@/ui';

const KIND_TITLES: Record<string, string> = { disease: 'Hastalıklar', medication: 'Düzenli kullandığın ilaçlar' };

export default function ProfileScreen() {
  const p = usePalette();
  const { options, profiles, loading, error } = useProfiles();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const profile = profiles.find((item) => String(item.id) === id) ?? null;

  if (loading) return <ActivityIndicator style={styles.fill} color={p.ink} />;
  if (!options)
    return (
      <View style={styles.page}>
        <Notice tone="error">{error ?? 'Seçenekler yüklenemedi.'}</Notice>
      </View>
    );
  return (
    <ProfileForm
      key={profile?.id ?? 'yeni'}
      options={options}
      initial={profile ? formFrom(profile) : emptyForm()}
      id={profile?.id}
    />
  );
}

function ProfileForm({ options, initial, id }: { options: Options; initial: FormState; id?: number }) {
  const p = usePalette();
  const { save } = useProfiles();
  const [form, setForm] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof FormState>(field: K, value: FormState[K]) => setForm((f) => ({ ...f, [field]: value }));
  const kinds = [...new Set(options.conditions.map((c) => c.kind))];

  const submit = async () => {
    const checked = toInput(form, options);
    if ('error' in checked) {
      setError(checked.error);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const saved = await save(checked.input, id);
      if (saved.warnings.length) Alert.alert('Profil kaydedildi', saved.warnings.join('\n\n'));
      router.back();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <KeyboardAvoidingView style={styles.fill} behavior="padding">
      <ScrollView contentContainerStyle={styles.page} keyboardShouldPersistTaps="handled">
        <Field
          label="Ad (isteğe bağlı)"
          value={form.display_name}
          onChangeText={(v) => set('display_name', v)}
          maxLength={80}
        />

        {kinds.map((kind) => (
          <Select
            key={kind}
            label={KIND_TITLES[kind] ?? 'Diğer durumlar'}
            hint={
              kind === 'disease'
                ? 'Seçtiklerine göre etiketlerde sana özel uyarı gösterilir. Listede yoksa o konuda kontrol yapılamaz.'
                : undefined
            }
            multiple
            options={options.conditions.filter((c) => c.kind === kind).map(({ code, name }) => ({ code, name }))}
            selected={form.conditions}
            onPick={(code) => set('conditions', toggle(form.conditions, code))}
          />
        ))}
        <Select
          label="Alerjiler"
          multiple
          options={options.allergens}
          selected={form.allergies}
          onPick={(code) => set('allergies', toggle(form.allergies, code))}
        />
        <Select
          label="İntoleranslar"
          hint="Alerji değil ama sana dokunan içerikler, örneğin laktoz."
          multiple
          options={options.allergens.filter((a) => !form.allergies.includes(a.code))}
          selected={form.intolerances}
          onPick={(code) => set('intolerances', toggle(form.intolerances, code))}
        />
        <Select
          label="Beslenme biçimi"
          options={options.diet_patterns}
          selected={[form.diet_pattern]}
          onPick={(code) => set('diet_pattern', code)}
        />
        <Select label="Cinsiyet" options={options.sexes} selected={[form.sex]} onPick={(code) => set('sex', code)} />
        {form.sex === 'female' ? (
          <Select
            label="Gebelik / emzirme"
            hint="Gebelikte kaçınılması gereken içerikler için uyarı eklenir."
            options={options.life_stages}
            selected={[form.life_stage]}
            onPick={(code) => set('life_stage', code)}
          />
        ) : null}

        <Section title="Vücut bilgileri" hint="Günlük enerji ve besin ihtiyacını hesaplamak için kullanılır.">
          <View style={styles.row}>
            <View style={styles.cell}>
              <Field
                label="Yaş"
                value={form.age}
                onChangeText={(v) => set('age', v)}
                keyboardType="number-pad"
                maxLength={3}
              />
            </View>
            <View style={styles.cell}>
              <Field
                label="Boy (cm)"
                value={form.height_cm}
                onChangeText={(v) => set('height_cm', v)}
                keyboardType="decimal-pad"
                maxLength={5}
              />
            </View>
            <View style={styles.cell}>
              <Field
                label="Kilo (kg)"
                value={form.weight_kg}
                onChangeText={(v) => set('weight_kg', v)}
                keyboardType="decimal-pad"
                maxLength={5}
              />
            </View>
          </View>
        </Section>

        <Select
          label="Aktivite düzeyi"
          options={options.activity_levels.map(({ code, name, example }) => ({ code, name, detail: example }))}
          selected={[form.activity_level]}
          onPick={(code) => set('activity_level', code)}
        />
        <Select label="Hedef" options={options.goals} selected={[form.goal]} onPick={(code) => set('goal', code)} />

        <Field
          label="Sağlık notu (isteğe bağlı)"
          value={form.health_context}
          onChangeText={(v) => set('health_context', v)}
          multiline
          maxLength={2000}
          style={[styles.note, { color: p.ink, borderColor: p.rule, backgroundColor: p.card }]}
          hint="Listede olmayan bir durumu buraya yazabilirsin. Not tek başına uyarı üretmez."
        />

        {error ? <Notice tone="error">{error}</Notice> : null}
        <Button title="Profili kaydet" busy={busy} onPress={submit} />
        <Text style={[styles.footnote, { color: p.mute }]}>Profil bilgilerin yalnızca bu telefonda saklanır.</Text>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  page: { padding: 20, gap: 22, paddingBottom: 40 },
  row: { flexDirection: 'row', gap: 10 },
  cell: { flex: 1 },
  note: { minHeight: 90, borderWidth: 1.5, borderRadius: 14, padding: 12, fontSize: 16, textAlignVertical: 'top' },
  footnote: { fontSize: 13, lineHeight: 18 },
});
