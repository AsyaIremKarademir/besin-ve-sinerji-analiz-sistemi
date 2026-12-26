const FOLDED: Record<string, string> = {
  ç: 'c',
  ğ: 'g',
  ı: 'i',
  ö: 'o',
  ş: 's',
  ü: 'u',
  â: 'a',
  î: 'i',
  û: 'u',
};
const FRACTIONS: Record<string, string> = { '½': ' 1/2 ', '¼': ' 1/4 ', '¾': ' 3/4 ', '⅓': ' 1/3 ', '⅔': ' 2/3 ' };

export const WORD = '[\\p{L}\\p{N}_]';

const NOISE = /[^\p{L}\p{N}_\s.,/]/gu;
const PUNCTUATION = /[^\p{L}\p{N}_\s]/gu;
const DIGIT_LETTER = /(\p{Nd})([\p{L}\p{Nl}\p{No}])/gu;
const LETTER_DIGIT = /([\p{L}\p{Nl}\p{No}])(\p{Nd})/gu;

export function squeeze(text: string): string {
  return text.trim().split(/\s+/).join(' ');
}

export function turkishLower(text: string): string {
  return text.replaceAll('I', 'ı').replaceAll('İ', 'i').toLowerCase();
}

export function fold(text: string): string {
  return text.replace(/[çğıöşüâîû]/g, (letter) => FOLDED[letter]);
}

export function normalize(raw: string): string {
  const text = raw.normalize('NFC').replace(/[½¼¾⅓⅔]/g, (symbol) => FRACTIONS[symbol]);
  return squeeze(
    turkishLower(text)
      .replace(/[’']/g, '')
      .replace(NOISE, ' ')
      .replace(DIGIT_LETTER, '$1 $2')
      .replace(LETTER_DIGIT, '$1 $2'),
  );
}

export function normalizeTerm(text: string): string {
  return squeeze(normalize(text).replace(PUNCTUATION, ' '));
}

export function escapeRegExp(text: string): string {
  return text.replace(/[\\^$.*+?()[\]{}|/]/g, '\\$&');
}

const SEPARATORS = new RegExp(
  `(?<!\\p{Nd}),|,(?!\\p{Nd})|[;+&\\n!?]|\\.(?!\\p{Nd})|(?<!${WORD})(?:ve|ile|veya)(?!${WORD})`,
  'u',
);

export function splitSegments(text: string): string[] {
  return turkishLower(text.normalize('NFC'))
    .split(SEPARATORS)
    .map((part) =>
      normalize(part)
        .replace(/^[ .,]+|[ .,]+$/g, '')
        .split(' ')
        .filter((token) => token && token !== '.' && token !== ',')
        .join(' '),
    )
    .filter(Boolean);
}
