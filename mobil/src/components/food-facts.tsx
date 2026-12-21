import Ionicons from '@expo/vector-icons/Ionicons';
import { useIsFocused } from 'expo-router';
import { type ReactNode, useEffect, useState } from 'react';
import { Linking, PanResponder, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import Animated, {
  cancelAnimation,
  Easing,
  ReduceMotion,
  useAnimatedProps,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';
import Svg, { Circle, SvgXml } from 'react-native-svg';
import { scheduleOnRN } from 'react-native-worklets';

import { getFacts } from '@/api/client';
import { useConnection } from '@/api/connection-context';
import type { Fact, FactsData, FactTone } from '@/api/types';

const SHOW_MS = 10000;
const SLIDE_MS = 550;
const SWIPE = 45;
const MAX_FONT_SCALE = 1.3;
const RING = 2 * Math.PI * 21;

type Tone = { from: string; to: string; ink: string; blob: string; soft: string; track: string; bar: string };

const LIGHT_ON_DARK = {
  soft: 'rgba(255,255,255,0.14)',
  track: 'rgba(255,255,255,0.18)',
  bar: 'rgba(255,255,255,0.55)',
};
const DARK_ON_LIGHT = { soft: 'rgba(40,25,10,0.1)', track: 'rgba(40,25,10,0.13)', bar: 'rgba(40,25,10,0.5)' };

const TONES: Record<FactTone, Tone> = {
  lemon: { from: '#ffe77a', to: '#fbc92c', ink: '#2a2110', blob: '#fff6cd', ...DARK_ON_LIGHT },
  lentil: { from: '#ffb684', to: '#ee8049', ink: '#2b150a', blob: '#ffdcc0', ...DARK_ON_LIGHT },
  leaf: { from: '#33805a', to: '#174a33', ink: '#f8f6e3', blob: '#dcebc0', ...LIGHT_ON_DARK },
  plum: { from: '#75457f', to: '#3c1f48', ink: '#fdf1f4', blob: '#efd3e2', ...LIGHT_ON_DARK },
  cream: { from: '#fff6df', to: '#f6dca8', ink: '#2b2113', blob: '#ffcfa3', ...DARK_ON_LIGHT },
  sky: { from: '#dbf1f4', to: '#9dd0dd', ink: '#122a31', blob: '#f8fdfc', ...DARK_ON_LIGHT },
  rose: { from: '#ffe0d5', to: '#f2ac9b', ink: '#33160f', blob: '#fff4ec', ...DARK_ON_LIGHT },
};

const AnimatedCircle = Animated.createAnimatedComponent(Circle);
const memory: { address: string; data: FactsData | null; at: number } = { address: '', data: null, at: 0 };

function useFacts(): FactsData | null {
  const { connection } = useConnection();
  const [loaded, setLoaded] = useState<{ address: string; data: FactsData } | null>(
    memory.data ? { address: memory.address, data: memory.data } : null,
  );
  const ready = loaded !== null && loaded.address === connection?.address;

  useEffect(() => {
    if (!connection || ready) return;
    let live = true;
    getFacts(connection).then(
      (data) => {
        if (!live || !data.slides.length) return;
        memory.address = connection.address;
        memory.data = data;
        memory.at = Math.floor(Math.random() * data.slides.length);
        setLoaded({ address: connection.address, data });
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [connection, ready]);

  return ready ? loaded.data : null;
}

export function FoodFacts() {
  const data = useFacts();
  return data ? <Carousel data={data} /> : null;
}

function cardHeight(width: number): number {
  if (width < 310) return 584;
  return width < 358 ? 540 : 500;
}

type Page = { id: number; at: number; step: number };

function Carousel({ data }: { data: FactsData }) {
  const focused = useIsFocused();
  const { fontScale } = useWindowDimensions();
  const [pages, setPages] = useState<Page[]>(() => [{ id: 0, at: memory.at, step: 0 }]);
  const [width, setWidth] = useState(0);
  const [paused, setPaused] = useState(false);
  const progress = useSharedValue(0);

  const page = pages[pages.length - 1];
  const fact = data.slides[page.at];
  const tone = TONES[fact.tone];
  const running = focused && !paused && width > 0;
  const height = cardHeight(width) + (Math.min(Math.max(fontScale, 1), MAX_FONT_SCALE) - 1) * 420;

  const move = (step: number) =>
    setPages((all) => {
      const last = all[all.length - 1];
      const at = (last.at + step + data.slides.length) % data.slides.length;
      return [last, { id: last.id + 1, at, step }];
    });

  useEffect(() => {
    memory.at = page.at;
  }, [page.at]);

  useEffect(() => {
    progress.set(0);
  }, [page.id, progress]);

  useEffect(() => {
    if (!running) return;
    const count = data.slides.length;
    const next = () =>
      setPages((all) => {
        const last = all[all.length - 1];
        return last.id === page.id ? [last, { id: last.id + 1, at: (last.at + 1) % count, step: 1 }] : all;
      });
    const left = (1 - progress.get()) * SHOW_MS;
    progress.set(
      withTiming(1, { duration: left, easing: Easing.linear, reduceMotion: ReduceMotion.Never }, (finished) => {
        if (finished) scheduleOnRN(next);
      }),
    );
    return () => cancelAnimation(progress);
  }, [running, page.id, progress, data.slides.length]);

  const ring = useAnimatedProps(() => ({ strokeDashoffset: RING * (1 - progress.get()) }));

  const [swipe] = useState(() =>
    PanResponder.create({
      onMoveShouldSetPanResponder: (_, g) => Math.abs(g.dx) > 12 && Math.abs(g.dx) > Math.abs(g.dy) * 1.5,
      onPanResponderTerminationRequest: () => false,
      onPanResponderRelease: (_, g) => {
        if (Math.abs(g.dx) <= SWIPE) return;
        const step = g.dx < 0 ? 1 : -1;
        setPages((all) => {
          const last = all[all.length - 1];
          const at = (last.at + step + data.slides.length) % data.slides.length;
          return [last, { id: last.id + 1, at, step }];
        });
      },
    }),
  );

  return (
    <View
      accessibilityLabel="Besinler hakkında kısa bilgiler"
      onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
      style={[styles.card, { height, backgroundColor: tone.to }]}
      {...swipe.panHandlers}>
      {width > 0
        ? pages.map((item) => (
            <Panel
              key={item.id}
              width={width}
              enter={item.step}
              leave={item.id === page.id ? 0 : page.step}
              fact={data.slides[item.at]}
              drawings={data.drawings}
            />
          ))
        : null}
      <View style={styles.controls}>
        <RoundButton label="Önceki bilgi" color={tone.soft} onPress={() => move(-1)}>
          <Ionicons name="chevron-back" size={22} color={tone.ink} />
        </RoundButton>
        <RoundButton
          label={paused ? 'Otomatik geçişi başlat' : 'Otomatik geçişi durdur'}
          color={tone.soft}
          onPress={() => setPaused(!paused)}>
          <Svg width={46} height={46} viewBox="0 0 46 46" style={styles.ring}>
            <Circle cx={23} cy={23} r={21} stroke={tone.track} strokeWidth={3} fill="none" />
            <AnimatedCircle
              animatedProps={ring}
              cx={23}
              cy={23}
              r={21}
              stroke={tone.ink}
              strokeWidth={3}
              strokeLinecap="round"
              strokeDasharray={[RING, RING]}
              fill="none"
            />
          </Svg>
          <Ionicons name={paused ? 'play' : 'pause'} size={18} color={tone.ink} />
        </RoundButton>
        <RoundButton label="Sonraki bilgi" color={tone.soft} onPress={() => move(1)}>
          <Ionicons name="chevron-forward" size={22} color={tone.ink} />
        </RoundButton>
        <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.count, { color: tone.ink }]}>
          {page.at + 1} / {data.slides.length}
        </Text>
      </View>
    </View>
  );
}

function RoundButton({
  label,
  color,
  onPress,
  children,
}: {
  label: string;
  color: string;
  onPress: () => void;
  children: ReactNode;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={({ pressed }) => [styles.round, { backgroundColor: color, opacity: pressed ? 0.6 : 1 }]}>
      {children}
    </Pressable>
  );
}

function Panel({
  width,
  enter,
  leave,
  fact,
  drawings,
}: {
  width: number;
  enter: number;
  leave: number;
  fact: Fact;
  drawings: Record<string, string>;
}) {
  const tone = TONES[fact.tone];
  const x = useSharedValue(enter * width);

  useEffect(() => {
    x.set(withTiming(-leave * width, { duration: SLIDE_MS, easing: Easing.out(Easing.cubic) }));
  }, [leave, width, x]);

  const moving = useAnimatedStyle(() => ({ transform: [{ translateX: x.get() }] }));
  const hidden = leave !== 0;

  return (
    <Animated.View
      aria-hidden={hidden}
      importantForAccessibility={hidden ? 'no-hide-descendants' : 'auto'}
      pointerEvents={hidden ? 'none' : 'auto'}
      style={[
        styles.panel,
        { backgroundColor: tone.to, backgroundImage: `linear-gradient(135deg, ${tone.from}, ${tone.to})` },
        moving,
      ]}>
      <Scene art={fact.art} tone={tone} drawings={drawings} />
      <View style={styles.copy}>
        {fact.figure ? (
          <View style={styles.figure}>
            <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.value, { color: tone.ink }]}>
              {fact.figure.value}
              <Text style={styles.unit}> {fact.figure.unit}</Text>
            </Text>
            <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.caption, { color: tone.ink }]}>
              {fact.figure.label}
              {'\n'}100 g {fact.figure.food}
            </Text>
          </View>
        ) : null}
        <Text
          accessibilityRole="header"
          maxFontSizeMultiplier={MAX_FONT_SCALE}
          style={[fact.figure ? styles.smallTitle : styles.title, { color: tone.ink }]}>
          {fact.title}
        </Text>
        <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.text, { color: tone.ink }]}>
          {fact.text}
        </Text>
        {fact.compare ? <Comparison rows={fact.compare} tone={tone} /> : null}
      </View>
      <Pressable
        accessibilityRole="link"
        hitSlop={8}
        onPress={() => Linking.openURL(fact.url).catch(() => undefined)}
        style={[styles.source, { backgroundColor: tone.soft }]}>
        <Text maxFontSizeMultiplier={MAX_FONT_SCALE} numberOfLines={1} style={[styles.sourceText, { color: tone.ink }]}>
          Kaynak: {fact.source}
        </Text>
      </Pressable>
    </Animated.View>
  );
}

function Scene({ art, tone, drawings }: { art: string[]; tone: Tone; drawings: Record<string, string> }) {
  const still = useReducedMotion();
  const lift = useSharedValue(0);

  useEffect(() => {
    if (still) return;
    lift.set(
      withDelay(SLIDE_MS, withRepeat(withTiming(-6, { duration: 3000, easing: Easing.inOut(Easing.sin) }), -1, true)),
    );
    return () => cancelAnimation(lift);
  }, [lift, still]);

  const main = useAnimatedStyle(() => ({ transform: [{ translateY: lift.get() }] }));
  const side = useAnimatedStyle(() => ({ transform: [{ translateY: -6 - lift.get() }] }));
  const pair = art.length > 1;

  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={styles.scene}>
      <View
        style={[
          styles.blob,
          {
            backgroundColor: tone.blob,
            backgroundImage: `radial-gradient(circle at 34% 26%, #ffffff, ${tone.blob} 62%)`,
          },
        ]}
      />
      {pair ? (
        <Animated.View style={[styles.side, side]}>
          <SvgXml xml={drawings[art[1]]} width="100%" height="100%" />
        </Animated.View>
      ) : null}
      <Animated.View style={[pair ? styles.main : styles.only, main]}>
        <SvgXml xml={drawings[art[0]]} width="100%" height="100%" />
      </Animated.View>
    </View>
  );
}

function Comparison({ rows, tone }: { rows: NonNullable<Fact['compare']>; tone: Tone }) {
  return (
    <View style={styles.compare}>
      {rows.map((row, index) => (
        <View key={row.food} accessible accessibilityLabel={`${row.food} ${row.amount}`} style={styles.row}>
          <Text
            maxFontSizeMultiplier={MAX_FONT_SCALE}
            numberOfLines={1}
            style={[styles.rowText, styles.rowName, { color: tone.ink }]}>
            {row.food}
          </Text>
          <View style={[styles.track, { backgroundColor: tone.track }]}>
            <View
              style={[
                styles.bar,
                { width: `${Math.max(row.share, 4)}%`, backgroundColor: index ? tone.bar : tone.ink },
              ]}
            />
          </View>
          <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.rowText, styles.rowAmount, { color: tone.ink }]}>
            {row.amount}
          </Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: 26, overflow: 'hidden' },
  panel: { ...StyleSheet.absoluteFill, paddingHorizontal: 20, paddingTop: 14 },
  scene: { height: 134, alignItems: 'center', justifyContent: 'center' },
  blob: {
    width: 134,
    height: 134,
    borderTopLeftRadius: 72,
    borderTopRightRadius: 58,
    borderBottomRightRadius: 64,
    borderBottomLeftRadius: 70,
    boxShadow: '0 14px 24px -8px rgba(30,15,0,0.28)',
  },
  only: { position: 'absolute', width: 106, height: 106, left: '50%', marginLeft: -53, top: 17 },
  main: { position: 'absolute', width: 94, height: 94, left: '50%', marginLeft: -72, top: 38 },
  side: { position: 'absolute', width: 64, height: 64, left: '50%', marginLeft: 9, top: 16 },
  copy: { marginTop: 14 },
  figure: { flexDirection: 'row', alignItems: 'flex-end', gap: 12, marginBottom: 6 },
  value: { fontSize: 46, lineHeight: 50, fontWeight: '800', letterSpacing: -1.5 },
  unit: { fontSize: 20, fontWeight: '700', letterSpacing: 0 },
  caption: { flexShrink: 1, fontSize: 14, lineHeight: 18, fontWeight: '500', paddingBottom: 6 },
  title: { fontSize: 26, lineHeight: 31, fontWeight: '800', letterSpacing: -0.4 },
  smallTitle: { fontSize: 20, lineHeight: 25, fontWeight: '800', letterSpacing: -0.2 },
  text: { fontSize: 15, lineHeight: 22, marginTop: 6, opacity: 0.9 },
  compare: { gap: 6, marginTop: 10 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  rowText: { fontSize: 13, lineHeight: 17, fontWeight: '600' },
  rowName: { width: 112 },
  rowAmount: { minWidth: 62, textAlign: 'right', fontVariant: ['tabular-nums'] },
  track: { flex: 1, height: 10, borderRadius: 5, overflow: 'hidden' },
  bar: { height: '100%', borderRadius: 5 },
  source: {
    position: 'absolute',
    bottom: 70,
    left: 18,
    maxWidth: '88%',
    borderRadius: 16,
    paddingHorizontal: 12,
    paddingVertical: 6,
  },
  sourceText: { fontSize: 13, lineHeight: 17, fontWeight: '500' },
  controls: { position: 'absolute', left: 18, bottom: 14, flexDirection: 'row', alignItems: 'center', gap: 8 },
  round: { width: 46, height: 46, borderRadius: 23, alignItems: 'center', justifyContent: 'center' },
  ring: { position: 'absolute', transform: [{ rotate: '-90deg' }] },
  count: { fontSize: 14, fontWeight: '600', marginLeft: 6, fontVariant: ['tabular-nums'] },
});
