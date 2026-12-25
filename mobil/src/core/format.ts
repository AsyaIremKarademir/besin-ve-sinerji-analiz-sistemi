export function capitalize(text: string): string {
  if (!text) return text;
  const [first] = text;
  const upper = first === 'i' ? 'İ' : first === 'ı' ? 'I' : first.toUpperCase();
  return upper + text.slice(first.length);
}

export function round(value: number, digits = 0): number {
  const size = Math.abs(value);
  const scaled = size * 10 ** digits;
  const tie = Number.isInteger(size * 2 ** (digits + 1)) && scaled % 1 === 0.5;
  const whole = Math.floor(scaled);
  const result = tie ? (whole % 2 === 0 ? whole : whole + 1) / 10 ** digits : Number(size.toFixed(digits));
  return value < 0 ? -result : result;
}
