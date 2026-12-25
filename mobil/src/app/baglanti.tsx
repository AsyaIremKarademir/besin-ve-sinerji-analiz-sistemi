import { router } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, ScrollView, StyleSheet, Text } from 'react-native';

import { errorText, getStatus } from '@/api/client';
import { type Connection, normalizeAddress, PHONE } from '@/api/connection';
import { useConnection } from '@/api/connection-context';
import { databases } from '@/db/database';
import { usePalette } from '@/theme';
import { Button, Field, Notice, Section } from '@/ui';

export default function ConnectScreen() {
  const p = usePalette();
  const { connection, connect, disconnect } = useConnection();
  const computer = connection?.kind === 'computer' ? connection : null;
  const [address, setAddress] = useState(computer?.address.replace(/^http:\/\//, '') ?? '');
  const [key, setKey] = useState(computer?.key ?? '');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [preparing, setPreparing] = useState(false);

  const enter = async (value: Connection) => {
    await connect(value);
    if (router.canGoBack()) router.back();
    else router.replace('/');
  };

  const submit = async () => {
    const normalized = normalizeAddress(address);
    if (!normalized) {
      setError('Adresi bilgisayardaki gibi yaz, örneğin 192.168.1.5:8000');
      return;
    }
    if (!key.trim()) {
      setError('Bağlantı anahtarını yaz.');
      return;
    }
    const value: Connection = { kind: 'computer', address: normalized, key: key.trim() };
    setBusy(true);
    setError(null);
    try {
      await getStatus(value);
      await enter(value);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const startOnPhone = async () => {
    setPreparing(true);
    setError(null);
    try {
      await databases();
      await enter(PHONE);
    } catch (e) {
      console.warn('Telefon verileri hazırlanamadı', String(e));
      setError('Telefondaki veriler hazırlanamadı. Telefonda boş yer olduğundan emin olup tekrar dene.');
    } finally {
      setPreparing(false);
    }
  };

  const forget = async () => {
    await disconnect();
    setAddress('');
    setKey('');
  };

  return (
    <KeyboardAvoidingView style={styles.fill} behavior="padding">
      <ScrollView contentContainerStyle={styles.page} keyboardShouldPersistTaps="handled">
        <Text style={[styles.lead, { color: p.ink }]}>
          Bilgisayarda API’yi aç. Ekranda yazan adresi ve bağlantı anahtarını buraya gir. Telefonla bilgisayar aynı
          Wi-Fi’da olmalı.
        </Text>
        <Field
          label="Adres"
          value={address}
          onChangeText={setAddress}
          placeholder="192.168.1.5:8000"
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          returnKeyType="next"
        />
        <Field
          label="Bağlantı anahtarı"
          value={key}
          onChangeText={setKey}
          placeholder="12 harf ve rakam"
          autoCapitalize="none"
          autoCorrect={false}
          secureTextEntry
          returnKeyType="go"
          onSubmitEditing={submit}
          hint="Anahtar yalnızca bu telefonda, şifreli olarak saklanır."
        />
        {error ? <Notice tone="error">{error}</Notice> : null}
        <Button title="Bağlan" busy={busy} disabled={preparing} onPress={submit} />
        {computer ? <Button title="Bu telefondaki bağlantıyı sil" kind="secondary" onPress={forget} /> : null}
        <Section
          title="Bilgisayar olmadan"
          hint="Deneme aşamasında. Bölümler sırayla telefona taşınıyor, taşınmayanlar henüz çalışmaz.">
          <Button title="Telefonda kullan" kind="secondary" busy={preparing} disabled={busy} onPress={startOnPhone} />
        </Section>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  page: { padding: 20, gap: 16 },
  lead: { fontSize: 16, lineHeight: 23 },
});
