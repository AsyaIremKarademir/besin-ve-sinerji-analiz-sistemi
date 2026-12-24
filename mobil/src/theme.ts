const palette = {
  ink: '#f8fafc',
  mute: '#9aa4c4',
  rule: '#262c52',
  ground: '#080b18',
  card: '#12162f',
  pith: '#1a1838',
  accent: '#7c3aed',
  onAccent: '#ffffff',
  violet: '#8b5cf6',
  blue: '#38bdf8',
  cyan: '#67e8f9',
  leaf: '#5eead4',
  rose: '#fb7185',
  amber: '#fbbf24',
  warn: '#f9a8d4',
  track: '#1e2447',
};

export type Palette = typeof palette;

export const FILL = {
  page: 'linear-gradient(160deg, #0b0e22 0%, #0d0a26 45%, #070a17 100%)',
  card: 'linear-gradient(155deg, #1b2047 0%, #0f132b 100%)',
  button: 'linear-gradient(135deg, #7c3aed, #4f46e5)',
  user: 'linear-gradient(135deg, #4c3a94, #24517f)',
  alert: 'linear-gradient(135deg, #5c1a40, #33204f)',
  spectrum: 'linear-gradient(90deg, #8b5cf6, #38bdf8 55%, #67e8f9)',
  normal: 'linear-gradient(90deg, #8b5cf6, #38bdf8)',
  good: 'linear-gradient(90deg, #38bdf8, #67e8f9)',
  low: 'linear-gradient(90deg, #db2777, #fb7185)',
  food: 'linear-gradient(90deg, #8b5cf6, #a78bfa)',
};

export function usePalette(): Palette {
  return palette;
}
