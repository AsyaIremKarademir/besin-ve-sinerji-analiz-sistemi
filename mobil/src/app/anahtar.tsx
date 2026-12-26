import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { KeyboardAvoidingView, Linking, ScrollView, StyleSheet, Text } from 'react-native';

import { errorText } from '@/api/client';
import { forgetGeminiKey, loadGeminiKey, saveGeminiKey } from '@/api/gemini-key';
import { usePalette } from '@/theme';
import { Button, Field, Notice } from '@/ui';

const KEY_PAGE = 'https://aistudio.google.com/apikey';

export default function GeminiKeyScreen() {
  const p = usePalette();
  const [stored, setStored] = useState(false);
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadGeminiKey().then((value) => setStored(value !== null));
  }, []);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await saveGeminiKey(key);
      if (router.canGoBack()) router.back();
      else router.replace('/profilim');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const forget = async () => {
    await forgetGeminiKey();
    setStored(false);
    setError(null);
  };

  return (
    <KeyboardAvoidingView style={styles.fill} behavior="padding">
      <ScrollView contentContainerStyle={styles.page} keyboardShouldPersistTaps="handled">
        <Text style={[styles.lead, { color: p.ink }]}>
          Öğün sohbeti, fotoğraf okuma ve “Yapay zekâya sor” özellikleri Google Gemini’yi kullanır. Bunun için kendi
          ücretsiz anahtarını bir kez gir.
        </Text>
        <Text style={[styles.body, { color: p.mute }]}>
          Öğün sohbetinde yazdığın mesajlar, öğününün besin değerleri ve günlük hedeflerin Google’a gönderilir.
          Profilindeki hastalık ve alerji bilgisi gönderilmez; bu uyarıları uygulama telefonda kendisi hesaplar.
        </Text>
        {stored ? <Notice tone="good">Bu telefonda bir anahtar kayıtlı.</Notice> : null}
        <Field
          label={stored ? 'Yeni anahtar' : 'Gemini anahtarı'}
          value={key}
          onChangeText={setKey}
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="off"
          secureTextEntry
          returnKeyType="go"
          onSubmitEditing={save}
          hint="Anahtar yalnızca bu telefonda, şifreli olarak saklanır ve sadece Google’a gönderilir."
        />
        {error ? <Notice tone="error">{error}</Notice> : null}
        <Button title="Anahtarı kaydet" busy={busy} disabled={!key.trim()} onPress={save} />
        <Button title="Google’dan anahtar al" kind="secondary" onPress={() => Linking.openURL(KEY_PAGE)} />
        {stored ? <Button title="Anahtarı bu telefondan sil" kind="secondary" onPress={forget} /> : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  page: { padding: 20, gap: 16 },
  lead: { fontSize: 16, lineHeight: 23 },
  body: { fontSize: 14, lineHeight: 20 },
});
