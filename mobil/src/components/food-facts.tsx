import Ionicons from '@expo/vector-icons/Ionicons';
import { useIsFocused } from 'expo-router';
import { type ReactNode, useEffect, useRef, useState } from 'react';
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

import { getFacts } from '@/api/client';
import type { Fact, FactsData, FactTone } from '@/api/types';
import { FILL } from '@/theme';

const SHOW_MS = 10000;
const SLIDE_MS = 550;
const SWIPE = 45;
const MAX_FONT_SCALE = 1.3;
const BUTTON = 36;
const RADIUS = BUTTON / 2 - 2;
const RING = 2 * Math.PI * RADIUS;

type Tone = {
  from: string;
  to: string;
  ink: string;
  blob: string;
  shade: string;
  soft: string;
  track: string;
  bar: string;
};

const NIGHT = {
  from: '#1f2352',
  to: '#0b0e20',
  ink: '#f8fafc',
  soft: 'rgba(148,163,255,0.16)',
  track: 'rgba(248,250,252,0.14)',
  bar: 'rgba(248,250,252,0.48)',
};

const TONES: Record<FactTone, Tone> = {
  lemon: { ...NIGHT, blob: '#fde68a', shade: 'rgba(245,158,11,0.45)' },
  lentil: { ...NIGHT, blob: '#fdba74', shade: 'rgba(249,115,22,0.45)' },
  leaf: { ...NIGHT, blob: '#86efac', shade: 'rgba(34,197,94,0.45)' },
  plum: { ...NIGHT, blob: '#f0abfc', shade: 'rgba(192,38,211,0.45)' },
  cream: { ...NIGHT, blob: '#fde7c7', shade: 'rgba(251,146,60,0.45)' },
  sky: { ...NIGHT, blob: '#a5f3fc', shade: 'rgba(34,211,238,0.45)' },
  rose: { ...NIGHT, blob: '#fecdd3', shade: 'rgba(251,113,133,0.45)' },
};

const AnimatedCircle = Animated.createAnimatedComponent(Circle);
const memory: { data: FactsData | null; at: number } = { data: null, at: 0 };

function useFacts(): FactsData | null {
  const [data, setData] = useState(memory.data);

  useEffect(() => {
    if (data) return;
    let live = true;
    getFacts().then(
      (facts) => {
        if (!live || !facts.slides.length) return;
        memory.data = facts;
        memory.at = Math.floor(Math.random() * facts.slides.length);
        setData(facts);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [data]);

  return data;
}

export function FoodFacts() {
  const data = useFacts();
  return data ? <Carousel data={data} /> : null;
}

function sizesFor(width: number, screenHeight: number, fontScale: number): { art: number; height: number } {
  const art = Math.round(Math.min(Math.max(screenHeight * 0.1, 64), 88));
  const text = width < 310 ? 210 : 170;
  return { art, height: art + text * Math.min(Math.max(fontScale, 1), MAX_FONT_SCALE) + BUTTON };
}

type Page = { id: number; at: number; step: number };

function Carousel({ data }: { data: FactsData }) {
  const focused = useIsFocused();
  const { fontScale, height: screenHeight } = useWindowDimensions();
  const [pages, setPages] = useState<Page[]>(() => [{ id: 0, at: memory.at, step: 0 }]);
  const [width, setWidth] = useState(0);
  const [paused, setPaused] = useState(false);
  const progress = useSharedValue(0);
  const shown = useRef({ id: 0, ms: 0 });

  const page = pages[pages.length - 1];
  const fact = data.slides[page.at];
  const tone = TONES[fact.tone];
  const running = focused && !paused && width > 0;
  const { art, height } = sizesFor(width, screenHeight, fontScale);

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
    if (shown.current.id !== page.id) shown.current = { id: page.id, ms: 0 };
    const current = shown.current;
    progress.set(current.ms / SHOW_MS);
    if (!running) return;
    const count = data.slides.length;
    const next = () =>
      setPages((all) => {
        const last = all[all.length - 1];
        return last.id === page.id ? [last, { id: last.id + 1, at: (last.at + 1) % count, step: 1 }] : all;
      });
    const started = Date.now();
    const left = Math.max(SHOW_MS - current.ms, 0);
    const timer = setTimeout(next, left);
    progress.set(withTiming(1, { duration: left, easing: Easing.linear, reduceMotion: ReduceMotion.Never }));
    return () => {
      clearTimeout(timer);
      cancelAnimation(progress);
      current.ms += Date.now() - started;
    };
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
              artSize={art}
              enter={item.step}
              leave={item.id === page.id ? 0 : page.step}
              fact={data.slides[item.at]}
              drawings={data.drawings}
            />
          ))
        : null}
      <View style={styles.controls}>
        <RoundButton label="Önceki bilgi" color={tone.soft} onPress={() => move(-1)}>
          <Ionicons name="chevron-back" size={20} color={tone.ink} />
        </RoundButton>
        <RoundButton
          label={paused ? 'Otomatik geçişi başlat' : 'Otomatik geçişi durdur'}
          color={tone.soft}
          onPress={() => setPaused(!paused)}>
          <Svg width={BUTTON} height={BUTTON} viewBox={`0 0 ${BUTTON} ${BUTTON}`} style={styles.ring}>
            <Circle cx={BUTTON / 2} cy={BUTTON / 2} r={RADIUS} stroke={tone.track} strokeWidth={2.5} fill="none" />
            <AnimatedCircle
              animatedProps={ring}
              cx={BUTTON / 2}
              cy={BUTTON / 2}
              r={RADIUS}
              stroke="#67e8f9"
              strokeWidth={2.5}
              strokeLinecap="round"
              strokeDasharray={[RING, RING]}
              fill="none"
            />
          </Svg>
          <Ionicons name={paused ? 'play' : 'pause'} size={15} color={tone.ink} />
        </RoundButton>
        <RoundButton label="Sonraki bilgi" color={tone.soft} onPress={() => move(1)}>
          <Ionicons name="chevron-forward" size={20} color={tone.ink} />
        </RoundButton>
        <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.count, { color: tone.ink }]}>
          {page.at + 1}/{data.slides.length}
        </Text>
        <Pressable
          accessibilityRole="link"
          hitSlop={6}
          onPress={() => Linking.openURL(fact.url).catch(() => undefined)}
          style={styles.source}>
          <Text
            maxFontSizeMultiplier={MAX_FONT_SCALE}
            numberOfLines={2}
            style={[styles.sourceText, { color: tone.ink }]}>
            Kaynak: {fact.source}
          </Text>
        </Pressable>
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
      hitSlop={4}
      onPress={onPress}
      style={({ pressed }) => [styles.round, { backgroundColor: color, opacity: pressed ? 0.6 : 1 }]}>
      {children}
    </Pressable>
  );
}

function Panel({
  width,
  artSize,
  enter,
  leave,
  fact,
  drawings,
}: {
  width: number;
  artSize: number;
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
      <View style={styles.top}>
        <Scene art={fact.art} size={artSize} tone={tone} drawings={drawings} />
        <View style={styles.lead}>
          {fact.figure ? (
            <>
              <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.value, { color: tone.ink }]}>
                {fact.figure.value}
                <Text style={styles.unit}> {fact.figure.unit}</Text>
              </Text>
              <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.caption, { color: tone.ink }]}>
                {fact.figure.label}
                {'\n'}100 g {fact.figure.food}
              </Text>
            </>
          ) : (
            <Title fact={fact} tone={tone} />
          )}
        </View>
      </View>
      {fact.figure ? <Title fact={fact} tone={tone} /> : null}
      <Text maxFontSizeMultiplier={MAX_FONT_SCALE} style={[styles.text, { color: tone.ink }]}>
        {fact.text}
      </Text>
      {fact.compare ? <Comparison rows={fact.compare} tone={tone} /> : null}
    </Animated.View>
  );
}

function Title({ fact, tone }: { fact: Fact; tone: Tone }) {
  return (
    <Text
      accessibilityRole="header"
      maxFontSizeMultiplier={MAX_FONT_SCALE}
      style={[fact.figure ? styles.smallTitle : styles.title, { color: tone.ink }]}>
      {fact.title}
    </Text>
  );
}

function Scene({
  art,
  size,
  tone,
  drawings,
}: {
  art: string[];
  size: number;
  tone: Tone;
  drawings: Record<string, string>;
}) {
  const still = useReducedMotion();
  const lift = useSharedValue(0);

  useEffect(() => {
    if (still) return;
    lift.set(
      withDelay(SLIDE_MS, withRepeat(withTiming(-3, { duration: 3000, easing: Easing.inOut(Easing.sin) }), -1, true)),
    );
    return () => cancelAnimation(lift);
  }, [lift, still]);

  const main = useAnimatedStyle(() => ({ transform: [{ translateY: lift.get() }] }));
  const side = useAnimatedStyle(() => ({ transform: [{ translateY: -3 - lift.get() }] }));
  const pair = art.length > 1;

  return (
    <View
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={{ width: size, height: size }}>
      <View
        style={[
          styles.blob,
          {
            backgroundColor: tone.blob,
            boxShadow: `0 0 20px 2px ${tone.shade}`,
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
                { width: `${Math.max(row.share, 4)}%` },
                index ? { backgroundColor: tone.bar } : { backgroundImage: FILL.spectrum },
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
  card: { borderWidth: 1, borderColor: '#39408a', borderRadius: 22, overflow: 'hidden' },
  panel: { ...StyleSheet.absoluteFill, paddingHorizontal: 16, paddingTop: 14 },
  top: { flexDirection: 'row', alignItems: 'center', gap: 14, marginBottom: 10 },
  lead: { flex: 1 },
  blob: {
    width: '100%',
    height: '100%',
    borderTopLeftRadius: 45,
    borderTopRightRadius: 36,
    borderBottomRightRadius: 40,
    borderBottomLeftRadius: 44,
  },
  only: { position: 'absolute', width: '80%', height: '80%', left: '10%', top: '12%' },
  main: { position: 'absolute', width: '70%', height: '70%', left: '2%', top: '29%' },
  side: { position: 'absolute', width: '48%', height: '48%', left: '52%', top: '10%' },
  value: { fontSize: 32, lineHeight: 36, fontWeight: '800', letterSpacing: -1 },
  unit: { fontSize: 16, fontWeight: '700', letterSpacing: 0 },
  caption: { fontSize: 13, lineHeight: 17, fontWeight: '500' },
  title: { fontSize: 20, lineHeight: 25, fontWeight: '800', letterSpacing: -0.3 },
  smallTitle: { fontSize: 16, lineHeight: 20, fontWeight: '800', letterSpacing: -0.2 },
  text: { fontSize: 14, lineHeight: 19, marginTop: 3, opacity: 0.9 },
  compare: { gap: 4, marginTop: 8 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  rowText: { fontSize: 12, lineHeight: 16, fontWeight: '600' },
  rowName: { width: 112 },
  rowAmount: { minWidth: 56, textAlign: 'right', fontVariant: ['tabular-nums'] },
  track: { flex: 1, height: 8, borderRadius: 4, overflow: 'hidden' },
  bar: { height: '100%', borderRadius: 4 },
  source: { flex: 1 },
  sourceText: { fontSize: 11, lineHeight: 14, textAlign: 'right', opacity: 0.8 },
  controls: {
    position: 'absolute',
    left: 14,
    right: 16,
    bottom: 12,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
  },
  round: { width: BUTTON, height: BUTTON, borderRadius: BUTTON / 2, alignItems: 'center', justifyContent: 'center' },
  ring: { position: 'absolute', transform: [{ rotate: '-90deg' }] },
  count: { fontSize: 13, fontWeight: '600', marginHorizontal: 4, fontVariant: ['tabular-nums'] },
});
