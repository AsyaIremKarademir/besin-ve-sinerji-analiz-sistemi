import { useColorScheme } from 'react-native';

const light = {
  ink: '#1f1a14',
  mute: '#665d4f',
  rule: '#cfc8b8',
  ground: '#ffffff',
  pith: '#fff7d9',
  lemon: '#ffd83d',
  onLemon: '#1f1a14',
  lentil: '#e0632a',
  leaf: '#2e7d43',
  warn: '#a8400f',
  peel: '#f2b705',
  track: '#ece6d8',
  alert: '#a8400f',
  hatch: '#fbe3d6',
};

const dark: typeof light = {
  ink: '#f5eedc',
  mute: '#b5aa94',
  rule: '#4a4332',
  ground: '#17140e',
  pith: '#2b2618',
  lemon: '#f5c92a',
  onLemon: '#1f1a14',
  lentil: '#e0632a',
  leaf: '#58a86c',
  warn: '#ff9a66',
  peel: '#f2b705',
  track: '#3b3526',
  alert: '#a8400f',
  hatch: '#4d2a18',
};

export type Palette = typeof light;

export function usePalette(): Palette {
  return useColorScheme() === 'dark' ? dark : light;
}
