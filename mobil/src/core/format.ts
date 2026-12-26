export function capitalize(text: string): string {
  if (!text) return text;
  const [first] = text;
  const upper = first === 'i' ? 'İ' : first === 'ı' ? 'I' : first.toUpperCase();
  return upper + text.slice(first.length);
}

export function join(words: string[]): string {
  return words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} ve ${words.at(-1)}`;
}

export function round(value: number, digits = 0): number {
  const size = Math.abs(value);
  const scaled = size * 10 ** digits;
  const tie = Number.isInteger(size * 2 ** (digits + 1)) && scaled % 1 === 0.5;
  const whole = Math.floor(scaled);
  const result = tie ? (whole % 2 === 0 ? whole : whole + 1) / 10 ** digits : Number(size.toFixed(digits));
  return value < 0 ? -result : result;
}

export function compact(value: number): string {
  const digits = value ? 5 - Math.floor(Math.log10(Math.abs(value))) : 0;
  return String(digits < 0 ? Number(value.toPrecision(6)) : round(value, digits));
}

export function number(value: number, digits = 1): string {
  const [whole, fraction = ''] = round(value, digits).toFixed(digits).split('.');
  const decimals = fraction.replace(/0+$/, '');
  return whole.replace(/\B(?=(\d{3})+$)/g, '.') + (decimals && `,${decimals}`);
}

export function amount(value: number, unit: string): string {
  return `${number(value, value >= 100 ? 0 : value >= 1 ? 1 : 2)} ${unit}`;
}

export const percent = (value: number) => `%${number(value, 0)}`;

export function localDay(moment = new Date()): string {
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${moment.getFullYear()}-${pad(moment.getMonth() + 1)}-${pad(moment.getDate())}`;
}

export function localTime(moment: Date): string {
  return [moment.getHours(), moment.getMinutes()].map((value) => String(value).padStart(2, '0')).join(':');
}
