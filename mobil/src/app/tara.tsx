import * as ImagePicker from 'expo-image-picker';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Alert, Image, KeyboardAvoidingView, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { errorText, readLabel } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import { usePalette } from '@/theme';
import { Button, Notice } from '@/ui';

const UNREADABLE_MARK = '[okunamadı]';
const LABEL_MAX_LENGTH = 3000;
const PICKER_OPTIONS: ImagePicker.ImagePickerOptions = {
  mediaTypes: ['images'],
  allowsEditing: true,
  quality: 0.85,
  exif: false,
};

type Photo = { uri: string; width: number; height: number };

export default function ScanScreen() {
  const p = usePalette();
  const { connection } = useConnection();
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [text, setText] = useState('');
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const takePicked = (result: ImagePicker.ImagePickerResult) => {
    if (result.canceled || !result.assets[0]) return;
    const asset = result.assets[0];
    setPhoto({ uri: asset.uri, width: asset.width, height: asset.height });
    setError(null);
    setNote(null);
  };

  useEffect(() => {
    ImagePicker.getPendingResultAsync().then((result) => {
      if (result && 'assets' in result) takePicked(result);
    });
  }, []);

  const takePhoto = async () => {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) {
      Alert.alert(
        'Kamera izni gerekli',
        'Etiketi çekebilmek için kamera izni ver. İzni telefonun ayarlarından da açabilirsin. İstersen fotoğrafı galeriden de seçebilirsin.',
      );
      return;
    }
    takePicked(await ImagePicker.launchCameraAsync(PICKER_OPTIONS));
  };

  const pickPhoto = async () => takePicked(await ImagePicker.launchImageLibraryAsync(PICKER_OPTIONS));

  const read = async () => {
    if (!connection || !photo) return;
    setReading(true);
    setError(null);
    setNote(null);
    try {
      const result = await readLabel(connection, photo.uri);
      setText(result.text);
      setNote(
        (result.has_unreadable
          ? `Bazı yerler okunamadı ve “${UNREADABLE_MARK}” diye işaretlendi. Bu kısımları paketten bakarak düzelt. `
          : '') +
          'Yapay zekâ yanlış okumuş olabilir: metni fotoğrafla karşılaştır, sonra Kontrol et’e bas. ' +
          `Bugün kalan okuma hakkın: ${result.requests_left}.`,
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setReading(false);
    }
  };

  const check = () => {
    const value = text.trim();
    if (!value) {
      setError('Önce fotoğrafı okut veya içindekiler listesini yaz.');
      return;
    }
    router.push({ pathname: '/sonuc', params: { text: value } });
  };

  return (
    <KeyboardAvoidingView style={styles.fill} behavior="padding">
      <ScrollView contentContainerStyle={styles.page} keyboardShouldPersistTaps="handled">
        <Text style={[styles.lead, { color: p.ink }]}>
          Paketin arkasındaki “İçindekiler” yazısını çek. Fotoğrafı çektikten sonra yalnızca o kısmı kalacak şekilde
          kırp.
        </Text>
        <View style={styles.row}>
          <View style={styles.cell}>
            <Button title="Fotoğraf çek" onPress={takePhoto} />
          </View>
          <View style={styles.cell}>
            <Button title="Galeriden seç" kind="secondary" onPress={pickPhoto} />
          </View>
        </View>

        {photo ? (
          <>
            <Image
              source={{ uri: photo.uri }}
              accessibilityLabel="Seçilen etiket fotoğrafı"
              resizeMode="contain"
              style={[styles.photo, { aspectRatio: photo.width / photo.height || 1, borderColor: p.rule }]}
            />
            <Button title={reading ? 'Okunuyor…' : 'Yazıyı oku'} busy={reading} onPress={read} />
            {reading ? (
              <Text style={[styles.small, { color: p.mute }]}>
                Google yoğunsa bu bir dakikayı bulabilir, uygulamayı kapatma.
              </Text>
            ) : null}
            <Text style={[styles.small, { color: p.mute }]}>
              Fotoğraf okunması için {connection?.kind === 'phone' ? 'doğrudan' : 'bilgisayar üzerinden'} Google
              Gemini’ye gönderilir, uygulamada saklanmaz. Konum bilgisi gönderilmez.
            </Text>
          </>
        ) : null}

        {note ? <Notice>{note}</Notice> : null}
        {error ? <Notice tone="error">{error}</Notice> : null}

        <View style={styles.field}>
          <Text style={[styles.label, { color: p.ink }]}>İçindekiler listesi</Text>
          <TextInput
            value={text}
            onChangeText={setText}
            multiline
            maxLength={LABEL_MAX_LENGTH}
            placeholder="Fotoğrafı okut ya da paketteki yazıyı buraya yaz"
            placeholderTextColor={p.mute}
            accessibilityLabel="İçindekiler listesi"
            style={[styles.input, { color: p.ink, borderColor: p.rule, backgroundColor: p.card }]}
          />
        </View>
        <Button title="Kontrol et" onPress={check} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  page: { padding: 20, gap: 16, paddingBottom: 40 },
  lead: { fontSize: 16, lineHeight: 23 },
  row: { flexDirection: 'row', gap: 10 },
  cell: { flex: 1 },
  photo: { width: '100%', maxHeight: 360, borderWidth: 1.5, borderRadius: 8 },
  small: { fontSize: 13, lineHeight: 18 },
  field: { gap: 6 },
  label: { fontSize: 15, fontWeight: '600' },
  input: { minHeight: 160, borderWidth: 1.5, borderRadius: 14, padding: 12, fontSize: 16, textAlignVertical: 'top' },
});
