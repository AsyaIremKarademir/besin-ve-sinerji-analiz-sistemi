import { router, useFocusEffect } from 'expo-router';
import { useHeaderHeight } from 'expo-router/react-navigation';
import { type ComponentRef, useCallback, useRef, useState } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from 'react-native';

import { type ChatMessage, useChat } from '@/api/chat-context';
import { loadGeminiKey } from '@/api/gemini-key';
import type { MealReply } from '@/api/types';
import { useConnection } from '@/api/connection-context';
import { useProfiles } from '@/api/profile-context';
import { Expander, format } from '@/components/bits';
import { Disclaimer } from '@/components/disclaimer';
import { FoodFacts } from '@/components/food-facts';
import { Markdown } from '@/components/markdown';
import { MealCard } from '@/components/meal-card';
import { NoProfile } from '@/components/no-profile';
import { NoteHint } from '@/components/note-hint';
import { FILL, usePalette } from '@/theme';
import { Notice } from '@/ui';

const EXAMPLES = [
  'Öğlen 1 kase mercimek çorbası, yarım limon ve 1 dilim tam buğday ekmeği',
  'Sabah 1 haşlanmış yumurta, 4 zeytin, 1 dilim beyaz peynir ve 1 çay bardağı çay',
  'Akşam 1 porsiyon kuru fasulye, 1 porsiyon pirinç pilavı ve 1 kase yoğurt',
];
const MAX_LENGTH = 1000;

export default function MealTab() {
  const p = usePalette();
  const headerHeight = useHeaderHeight();
  const { profile } = useProfiles();
  const chat = useChat();
  const { connection } = useConnection();
  const [text, setText] = useState('');
  const [needsKey, setNeedsKey] = useState(false);
  const scroll = useRef<ComponentRef<typeof ScrollView>>(null);

  useFocusEffect(
    useCallback(() => {
      if (connection?.kind === 'phone') loadGeminiKey().then((key) => setNeedsKey(key === null));
    }, [connection]),
  );

  if (!profile) return <NoProfile text="Öğün analizi için önce bir profil oluştur." />;
  const messages = chat.messages(profile.id);
  const busy = chat.busy(profile.id);

  const send = async (value: string) => {
    const clean = value.trim();
    if (!clean || busy) return;
    setText('');
    const ok = await chat.send(profile.id, clean);
    if (!ok) setText(clean);
  };

  return (
    <KeyboardAvoidingView style={styles.fill} behavior="padding" keyboardVerticalOffset={headerHeight}>
      <ScrollView
        ref={scroll}
        contentContainerStyle={styles.page}
        keyboardShouldPersistTaps="handled"
        onContentSizeChange={() => messages.length && scroll.current?.scrollToEnd({ animated: true })}>
        <NoteHint />
        {!messages.length ? (
          <>
            <FoodFacts />
            <Text style={[styles.sectionTitle, { color: p.ink }]}>Bir örnekle dene</Text>
            <Text style={[styles.small, { color: p.mute }]}>
              Miktarı yazman yeterli: kase, dilim, adet, bardak ya da gram.
            </Text>
            {EXAMPLES.map((example) => (
              <Pressable
                key={example}
                accessibilityRole="button"
                onPress={() => send(example)}
                style={({ pressed }) => [
                  styles.example,
                  { borderColor: p.rule, backgroundColor: p.card, opacity: pressed ? 0.7 : 1 },
                ]}>
                <Text style={[styles.body, { color: p.ink }]}>{example}</Text>
              </Pressable>
            ))}
            {connection?.kind === 'computer' && chat.status && !chat.status.chat_ai ? (
              <Text style={[styles.small, { color: p.mute }]}>
                Sohbet asistanı kapalı: bilgisayardaki .env dosyasına GEMINI_API_KEY eklenirse doğal dilde sohbet
                açılır.
              </Text>
            ) : null}
            {connection?.kind === 'phone' && needsKey ? (
              <Pressable accessibilityRole="button" onPress={() => router.push('/anahtar')} style={styles.keyHint}>
                <Text style={[styles.small, { color: p.mute }]}>
                  Öğünün anahtarsız da hesaplanır. Yapay zekâyla sohbet ederek anlatmak istersen{' '}
                  <Text style={[styles.underline, { color: p.ink }]}>Gemini anahtarını ekle</Text>.
                </Text>
              </Pressable>
            ) : null}
            <Disclaimer />
          </>
        ) : null}

        {messages.map((m) => (
          <Message key={m.id} message={m} />
        ))}
        {busy ? (
          <View style={styles.pending}>
            <ActivityIndicator color={p.ink} />
            <Text style={[styles.small, { color: p.mute }]}>Öğünün hesaplanıyor…</Text>
          </View>
        ) : null}
        {messages.length && !busy ? (
          <View>
            <Pressable accessibilityRole="button" onPress={() => chat.clear(profile.id)} style={styles.clear}>
              <Text style={[styles.small, styles.underline, { color: p.ink }]}>Sohbeti temizle</Text>
            </Pressable>
            <Text style={[styles.small, styles.center, { color: p.mute }]}>
              Bugünkü değerler de sıfırlanır. Geçmişe kaydedilen öğünler geçmişte ve haftalık listede kalır.
            </Text>
          </View>
        ) : null}
      </ScrollView>

      <View style={[styles.composer, { borderTopColor: p.rule, backgroundColor: p.ground }]}>
        <View style={styles.saveRow}>
          <Text style={[styles.small, { color: p.ink }]}>Analizleri geçmişe kaydet</Text>
          <Switch
            accessibilityLabel="Analizleri geçmişe kaydet"
            value={chat.save}
            onValueChange={chat.setSave}
            trackColor={{ true: p.accent, false: p.rule }}
          />
        </View>
        <View style={styles.inputRow}>
          <TextInput
            value={text}
            onChangeText={setText}
            placeholder={messages.length ? 'Başka ne yedin?' : 'Örneğin: 1 kase mercimek çorbası ve 1 dilim ekmek'}
            placeholderTextColor={p.mute}
            multiline
            maxLength={MAX_LENGTH}
            accessibilityLabel="Yediklerini yaz"
            style={[styles.input, { color: p.ink, borderColor: p.rule, backgroundColor: p.card }]}
          />
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Gönder"
            accessibilityState={{ disabled: busy || !text.trim() }}
            disabled={busy || !text.trim()}
            onPress={() => send(text)}
            style={[styles.send, { backgroundColor: busy || !text.trim() ? p.rule : p.accent }]}>
            <Text style={styles.sendText}>Gönder</Text>
          </Pressable>
        </View>
      </View>
    </KeyboardAvoidingView>
  );
}

function Message({ message }: { message: ChatMessage }) {
  const p = usePalette();
  if (message.role === 'user') {
    return (
      <View style={[styles.user, { backgroundColor: p.accent, backgroundImage: FILL.user }]}>
        <Text style={[styles.body, { color: p.onAccent }]}>{message.text}</Text>
      </View>
    );
  }
  if (message.error) return <Notice tone="error">{message.text}</Notice>;
  return (
    <View style={styles.bot}>
      <Markdown text={message.text} />
      {message.reply ? <ReplyExtras reply={message.reply} /> : null}
    </View>
  );
}

function ReplyExtras({ reply }: { reply: MealReply }) {
  const p = usePalette();
  return (
    <>
      {reply.card ? <MealCard card={reply.card} /> : null}
      {reply.breakdown?.length ? (
        <Expander title="Hangi besinden ne aldın?">
          {reply.breakdown.map((row) => (
            <View key={row.name} style={styles.tableBlock}>
              <Text style={[styles.body, styles.bold, { color: p.ink }]}>
                {row.name}: {format(row.total, 2)} {row.unit}
                {row.percent !== null ? ` (hedefin %${format(row.percent)})` : ''}
              </Text>
              {row.foods.map((f) => (
                <Text key={f.name} style={[styles.small, { color: p.mute }]}>
                  {f.name}: {f.value === null ? 'veri yok' : `${format(f.value, 2)} ${row.unit}`}
                </Text>
              ))}
            </View>
          ))}
        </Expander>
      ) : null}
      {reply.nutrients?.length ? (
        <Expander title="Bütün besin ögeleri">
          {reply.nutrients.map((n) => (
            <View key={n.name} style={styles.tableRow}>
              <Text style={[styles.small, styles.tableName, { color: p.ink }]}>{n.name}</Text>
              <Text style={[styles.small, { color: p.ink }]}>
                {n.amount === null ? '–' : `${format(n.amount, 2)} ${n.unit}`}
              </Text>
              <Text style={[styles.small, styles.tablePercent, { color: p.mute }]}>
                {n.percent === null ? n.data : `%${format(n.percent)}`}
              </Text>
            </View>
          ))}
          <Text style={[styles.small, { color: p.mute }]}>Yüzdeler günlük hedefe göredir.</Text>
        </Expander>
      ) : null}
      {reply.details ? (
        <Expander title="Notlar ve kaynaklar">
          <Markdown text={reply.details} size={14} />
        </Expander>
      ) : null}
      {reply.saved ? <Text style={[styles.small, { color: p.mute }]}>Bu analiz geçmişine kaydedildi.</Text> : null}
    </>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  page: { padding: 16, gap: 14, paddingBottom: 24 },
  sectionTitle: { fontSize: 18, fontWeight: '800' },
  body: { fontSize: 16, lineHeight: 23 },
  small: { fontSize: 13, lineHeight: 18 },
  bold: { fontWeight: '700' },
  center: { textAlign: 'center' },
  underline: { textDecorationLine: 'underline' },
  example: { borderWidth: 1, borderRadius: 14, padding: 12, minHeight: 44 },
  user: { alignSelf: 'flex-end', maxWidth: '85%', borderRadius: 14, padding: 12 },
  bot: { gap: 12 },
  pending: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  keyHint: { minHeight: 44, justifyContent: 'center' },
  clear: { alignSelf: 'center', minHeight: 44, justifyContent: 'center', paddingHorizontal: 12 },
  composer: { borderTopWidth: 1, paddingHorizontal: 12, paddingTop: 6, paddingBottom: 10, gap: 6 },
  saveRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  inputRow: { flexDirection: 'row', alignItems: 'flex-end', gap: 8 },
  input: {
    flex: 1,
    minHeight: 48,
    maxHeight: 120,
    borderWidth: 1.5,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 16,
  },
  send: { minHeight: 48, borderRadius: 10, paddingHorizontal: 16, justifyContent: 'center' },
  sendText: { color: '#ffffff', fontSize: 16, fontWeight: '700' },
  tableBlock: { gap: 2 },
  tableRow: { flexDirection: 'row', gap: 8, alignItems: 'baseline' },
  tableName: { flex: 1 },
  tablePercent: { width: 60, textAlign: 'right' },
});
