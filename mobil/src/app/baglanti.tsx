import { router } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, ScrollView, StyleSheet, Text } from 'react-native';

import { errorText, getStatus } from '@/api/client';
import { normalizeAddress } from '@/api/connection';
import { useConnection } from '@/api/connection-context';
import { usePalette } from '@/theme';
import { Button, Field, Notice } from '@/ui';

export default function ConnectScreen() {
  const p = usePalette();
  const { connection, connect, disconnect } = useConnection();
  const [address, setAddress] = useState(connection?.address.replace(/^http:\/\//, '') ?? '');
  const [key, setKey] = useState(connection?.key ?? '');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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
    const value = { address: normalized, key: key.trim() };
    setBusy(true);
    setError(null);
    try {
      await getStatus(value);
      await connect(value);
      if (router.canGoBack()) router.back();
      else router.replace('/');
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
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
        <Button title="Bağlan" busy={busy} onPress={submit} />
        {connection ? <Button title="Bu telefondaki bağlantıyı sil" kind="secondary" onPress={forget} /> : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  page: { padding: 20, gap: 16 },
  lead: { fontSize: 16, lineHeight: 23 },
});
