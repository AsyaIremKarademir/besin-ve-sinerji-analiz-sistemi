import { fold, normalizeTerm, squeeze, turkishLower, WORD } from './normalize';
import { closestMatch } from './similar';

export type Certainty = 'contains' | 'may_contain';
export type Tags = Record<string, Certainty>;

export type LabelIngredient = {
  name: string;
  aliases: string[];
  tags: string[];
  e_code: string | null;
  functions: string[];
  description: string | null;
  permitted: boolean;
  vegan: string | null;
  vegetarian: string | null;
  source_id: number | null;
  note: string | null;
};

export type LabelFunction = { code: string; name: string; aliases: string[]; description: string };

export type LabelEntry = {
  name: string;
  kind: 'ingredient' | 'class' | 'unknown' | 'explained';
  trace: boolean;
  declared: boolean;
  tags: Tags;
  ingredient: LabelIngredient | null;
  role: string | null;
  inferred: boolean;
  suggestion: string | null;
};

type LabelMatch = { name: string; tags: Tags; ingredient: LabelIngredient | null; inferred: boolean };
type SegmentMatch = { matches: LabelMatch[]; classes: string[]; unknown: string[] };
type Kind = 'ingredient' | 'declared' | 'trace' | 'free' | 'skip';
type Node = { text: string; kind: Kind; parent: number | null };

export const POSSIBLE_TAGS: Record<string, string[]> = {
  gluten_possible: ['gluten'],
  soy_possible: ['soy'],
  egg_possible: ['egg'],
  milk_possible: ['milk', 'lactose'],
  fish_possible: ['fish'],
};
export const ALLERGEN_TAGS = new Set(
  'gluten milk lactose egg soy peanut tree_nut fish shellfish mollusc sesame mustard celery lupin sulfite'.split(' '),
);
const FREE_FROM = new Map([
  ['glutensiz', ['gluten', 'gluten_possible']],
  ['laktozsuz', ['lactose']],
  ['sutsuz', ['milk', 'lactose', 'milk_possible']],
  ['yumurtasiz', ['egg', 'egg_possible']],
  ['soyasiz', ['soy', 'soy_possible']],
]);
const AMBIGUOUS_TERMS = ['fıstık', 'kuruyemiş', 'kuru yemiş'];
const AMBIGUOUS_TAGS = ['peanut', 'tree_nut'];
const GLUTEN_EXEMPT = ['glukoz şurubu', 'glukoz', 'maltodekstrin'];
const GLUTEN_EXEMPT_ORIGINS = ['buğday', 'arpa'];
const GROUP_NAMES = ['baharat', 'baharat çeşnisi', 'baharat karışımı', 'çeşni', 'enzim'];
const FILLER_CUTOFF = 0.8;
const FILLER_MIN_LENGTH = 7;
const SUGGESTION_CUTOFF = 0.8;

const words = (text: string) => new Set(text.trim().split(/\s+/));
const FILLERS = words(`
  ve veya ya da ile bu urun urunu urunun urunler urunleri urunlerle gida madde maddesi maddeleri bilesen
  iceren icerikli icerir icin gore en az cok minimum min maksimum max toplam miktar miktari miktarda miktarlarda
  oraninda orani eser iz g gr kg mg ml l adet organik dogal taze kuru kurutulmus kavrulmus cig pismis haslanmis rafine
  naturel sizma toz tozu halinde parca parcasi parcalari parcacik parcaciklari parcacikli dilim dilimleri ogutulmus
  cekilmis kirik butun tane taneleri rende rendesi rendelenmis pastorize sterilize uht homojenize konsantre
  konsantresi konsantreden sulandirilmis dondurulmus pure puresi ezme ezmesi oz ozu ozut ozutu ekstrakt ekstrakti
  ekstresi karisim karisimi karisik dolgu dolgusu kaplama kaplamasi kapli sos sosu krokan krokani modifiye hidrolize
  yuksek dusuk tam yagli yagsiz yarim az tuzsuz sekersiz katkisiz koruyucusuz bazli kaynakli elde edilen edilmis
  uretilen yapilan uretilmistir uretilmektedir islenmektedir paketlenmektedir paketlenmistir kullanilmistir
  tesis tesiste hat hatta ortam ortamda olarak diger cesitli alerjen alerjenler alerjik alerji uyari uyarisi bilgi
  bilgisi dikkat lutfen not icerik icindekiler isaretli belirtilen koyu yazilan bulunan bulunabilir
  degisen oranlarda dahil
  i ii iii iv v vi glutensizdir laktozsuzdur
  dir dur tir tur maks mak oran oranla kullanilan ek yagina acik siyah beyaz kirmizi sari yesil kahverengi mor
  yas sade aci tatli bol sadece yerli ithal sanayi citir kiyilmis kavrulmamis kabuksuz kabuklu ince kalin
  cozunebilir granul instant yapay kaliteli secilmis ozel cesidine gore oleik asitli koyulastirilmis yogunlastirilmis
  karamelize fermente isil islem gormus gorme pastorizasyon kismen kisimda yenilebilir gidada suda yagda damla
  kodlanmistir uzerine uzerinde uzerindedir paket ambalaj ambalaji kapak buyuk harfle harflerle yazilmistir
  bitkisel fazla cikolatadaki cikolatada maddedeki icerisinde icerisindeki dondurularak desen ozdes
  preparat preparati preparatlar preperat turev turevi turevleri mikrobiyal
`);
const PART_HEADS = words(`
  suyu unu yagi lifi pulpu tohumu tohumlari cekirdegi cekirdekleri yapragi yapraklari kabugu kabuklari jolesi gevregi
  cesnisi koku nektari kirmasi eksisi izolati enzimi patlagi kirintisi kirintilari cicegi ici sapi filizi ruseymi posasi pulu
`);
const BOUND_HEADS = new Set(['unu', 'sutu']);
const NON_ORIGIN_HEADS = new Set(['nisastasi', 'cayi']);

function regex(source: string, flags = ''): RegExp {
  const edge = `(?:(?<=${WORD})(?!${WORD})|(?<!${WORD})(?=${WORD}))`;
  return new RegExp(source.replaceAll('\\b', edge).replaceAll('\\w', WORD).replaceAll('\\d', '\\p{Nd}'), `${flags}u`);
}

const ORIGIN_HEADS: [RegExp, string][] = [
  [regex(String.raw`\byag(?:lar|i|lari)?$`), 'yagi'],
  [regex(String.raw`\bnisasta(?:lar|si|lari)?$`), 'nisastasi'],
  [regex(String.raw`\bun(?:lar|u|lari)?$`), 'unu'],
  [regex(String.raw`\blesitin(?:ler|i|leri)?$`), 'lesitini'],
];
const HEADER = regex(String.raw`\b(?:icindekiler|bilesenler\b|icerik(?:ler)?(?=\s*:))\s*:?`);
const STOP = regex(
  String.raw`(?:^|[.\n])\s*(?:besin degerleri|besin ogeleri|enerji ve besin|beslenme bilgi|ortalama enerji|saklama kosul|` +
    String.raw`son tuketim|tavsiye edilen|net miktar|net agirlik|net:|uretici|uretim yeri|uretim izin|parti no|mense|` +
    String.raw`isletme kayit|serin ve kuru|serin|(?:lutfen )?karistirarak|muhafaza|icilmeden|dogrudan gunes)` +
    String.raw`|[.\n,;\)\]]\s*(?:uretim tarihi|tavsiye edilen|son kullanma|tett\b|parti no|(?:paket|ambalaj|kapak) uzerin|` +
    String.raw`enerji ve besin|besin ogeleri|100 (?:g|ml) icin)` +
    String.raw`|\benerji\s*(?:[\(:]|\d|kj|kcal)|\bher 100 ?(?:g|ml)`,
  'g',
);
const TRACE_VERB =
  String.raw`icerebilir|bulunabilir|(?:icerme|bulunma)\w*\s+(?:ihtimal|risk|olasilig)\w*|islen(?:en|mekte|dig)\w*|` +
  String.raw`ayni\s+(?:uretim\s+)?(?:hat|tesis|ortam|makine|bant)\w*`;
const FREE_VERB =
  'icermez|icermemektedir|bulunmaz|bulunmamaktadir|yoktur|' +
  '(?:kullanil|edil|eklen|katil)m(?:amis|emis)tir|(?:kullanil|edil|eklen|katil)m(?:az|ez)';
const CONTAINS_VERB = 'icerir|icermektedir|bulunur|bulunmaktadir|vardir';
const VERB = regex(String.raw`\b(?:(${TRACE_VERB})|(${FREE_VERB})|(${CONTAINS_VERB}))\b`, 'g');
const ANY_VERB = regex(String.raw`\b(?:${TRACE_VERB}|${FREE_VERB}|${CONTAINS_VERB})\b`);
const TRACE_MARKER = regex(String.raw`\b(?:eser|iz)\s+miktar\w*`, 'g');
const DECLARATION = regex(String.raw`\balerj\w*[^:.,;\(\)]{0,25}:\s*([^.]*)`, 'g');
const KEPT = regex(
  String.raw`\b(?:alerj\w*|(?:eser|iz)\s+miktar\w*)[^.]*?\b(?:${TRACE_VERB}|${CONTAINS_VERB})\b` +
    String.raw`|\balerj\w*[^.\n]*|[^.\n]*\b(?:${TRACE_VERB}|${CONTAINS_VERB})\b`,
  'g',
);
const LETTER = '[\\p{L}\\p{Nl}\\p{No}]';
const PERCENT = regex(String.raw`%\s*\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s*%`, 'g');
const HYPHEN_BREAK = regex(String.raw`(?<=${LETTER})[\-\u00ad]\s*\n\s*(?!ve\b)(?=${LETTER})`, 'g');
const CODE_LIST = regex(String.raw`(\b[eE]\s*-?\s*\d{3,4})\s*,(?=\d{3})`, 'g');
const HAS_LETTER = regex(LETTER);
const SENTENCE_END = /(?:[iu]n[iu]z|m[iu]st[iu]r|m[ae]lidir|[ae]bilir|maktadir|mektedir)$/;
const LINE_BREAK = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;
const DIGITS = /^[\p{Nd}\u00b2\u00b3\u00b9\u2070-\u2079\u2080-\u2089]+$/u;
const OPEN = '([{';
const CLOSE = ')]}';

const isDigits = (text: string) => DIGITS.test(text);
const keyOf = (text: string) => fold(normalizeTerm(text));
const tokensOf = (key: string) => (key ? key.split(' ') : []);
const folded = (text: string) => fold(turkishLower(text));
const unique = <T>(items: T[]) => [...new Set(items)];

const HARD: Record<string, string> = { b: 'p', g: 'k', d: 't' };
const SOFT: Record<string, string> = { p: 'b', k: 'g', t: 'd' };
const changeEnd = (stem: string, letters: Record<string, string>) =>
  stem ? stem.slice(0, -1) + (letters[stem.slice(-1)] ?? stem.slice(-1)) : stem;

const SUFFIXES = 'lari leri lar ler dan den tan ten nin nun li lu'.split(' ');

function inflections(token: string): string[] {
  const stems = SUFFIXES.filter((s) => token.endsWith(s) && token.length - s.length >= 2).map((s) =>
    token.slice(0, -s.length),
  );
  stems.push(...stems.filter((s) => s.endsWith('n') && s.length > 3).map((s) => s.slice(0, -1)));
  stems.push(...stems.filter((s) => /(?:lar|ler)$/.test(s) && s.length > 5).map((s) => s.slice(0, -3)));
  const forms = [...stems];
  for (const stem of stems) {
    const soft = changeEnd(stem, SOFT);
    forms.push(`${stem}i`, `${stem}u`, `${soft}i`, `${soft}u`, `${stem}si`, `${stem}su`);
  }
  return unique(forms);
}

function possessed(token: string): string[] {
  const forms = [];
  if (/s[iu]$/.test(token) && token.length > 4) forms.push(token.slice(0, -2));
  if (/[iu]$/.test(token) && token.length > 2) {
    const stem = token.slice(0, -1);
    forms.push(stem, changeEnd(stem, HARD));
  }
  return forms;
}

function isMisspelledFiller(word: string): boolean {
  const key = fold(word);
  return key.length >= FILLER_MIN_LENGTH && closestMatch(key, FILLERS, FILLER_CUTOFF) !== null;
}

function withPossible(names: string[]): Tags {
  const tags: Tags = {};
  for (const name of names) tags[name] = 'contains';
  for (const name of Object.keys(tags)) for (const target of POSSIBLE_TAGS[name] ?? []) tags[target] ??= 'may_contain';
  return tags;
}

const mapTags = (tags: Tags, change: (tag: string, certainty: Certainty) => Certainty): Tags =>
  Object.fromEntries(Object.entries(tags).map(([tag, certainty]) => [tag, change(tag, certainty)]));

export class LabelMatcher {
  private terms = new Map<string, LabelMatch>();
  private names = new Map<string, string>();
  private classes = new Map<string, string>();
  private longest = 0;

  constructor(ingredients: LabelIngredient[], functions: LabelFunction[]) {
    for (const name of GROUP_NAMES) this.classes.set(keyOf(name), name);
    for (const f of functions) for (const term of [f.name, ...f.aliases]) this.classes.set(keyOf(term), f.name);
    const groups = new Map<string, LabelIngredient[]>();
    for (const item of ingredients) {
      const match = { name: item.name, tags: withPossible(item.tags), ingredient: item, inferred: false };
      for (const term of [item.name, ...item.aliases]) this.add(term, match);
      if (!item.e_code) continue;
      this.terms.set(keyOf(item.e_code), match);
      const [lettered] = /^E\d+[a-z]?/.exec(item.e_code)!;
      const [plain] = /^E\d+/.exec(item.e_code)!;
      for (const code of unique([lettered, plain])) {
        if (code === item.e_code) continue;
        const group = groups.get(code);
        if (group) group.push(item);
        else groups.set(code, [item]);
      }
    }
    for (const [code, items] of groups) {
      if (this.terms.has(keyOf(code))) continue;
      const tags = unique(items.flatMap((item) => item.tags));
      const name = `${code} (alt türü yazmıyor)`;
      const ingredient = { ...items[0], name, e_code: code, aliases: [], tags };
      this.terms.set(keyOf(code), { name, tags: withPossible(tags), ingredient, inferred: false });
    }
    for (const term of AMBIGUOUS_TERMS) {
      const tags = mapTags(withPossible(AMBIGUOUS_TAGS), () => 'may_contain');
      this.add(term, { name: term, tags, ingredient: null, inferred: false });
    }
    for (const key of [...this.terms.keys(), ...this.classes.keys()])
      this.longest = Math.max(this.longest, tokensOf(key).length);
  }

  private add(term: string, match: LabelMatch) {
    const key = keyOf(term);
    if (this.terms.has(key)) return;
    this.terms.set(key, match);
    this.names.set(key, term);
  }

  private lookup(gram: string[]): LabelMatch | string | undefined {
    const start = gram.slice(0, -1);
    const last = gram[gram.length - 1];
    for (const form of [last, ...inflections(last)]) {
      const key = [...start, form].join(' ');
      const found = this.classes.get(key) ?? this.terms.get(key);
      if (found !== undefined) return found;
    }
    return undefined;
  }

  private infer(token: string, afterMatch: boolean): LabelMatch | undefined {
    if (NON_ORIGIN_HEADS.has(token) || (afterMatch && BOUND_HEADS.has(token))) return undefined;
    for (const form of possessed(token)) {
      const found = this.terms.get(form);
      if (found) return { ...found, tags: mapTags(found.tags, () => 'may_contain'), inferred: true };
    }
    return undefined;
  }

  match(text: string, parent = ''): SegmentMatch {
    const spelled = tokensOf(normalizeTerm(text));
    const tokens = spelled.map(fold);
    const head = keyOf(parent);
    if (tokens.length && head) {
      for (const [pattern, suffix] of ORIGIN_HEADS) {
        if (!pattern.test(head)) continue;
        const found = this.terms.get([...tokens.filter((t) => !FILLERS.has(t)), suffix].join(' '));
        if (found) return { matches: [found], classes: [], unknown: [] };
      }
    }
    let matches: LabelMatch[] = [];
    const classes: string[] = [];
    const unknown: string[][] = [];
    const free = new Set<string>();
    let i = 0;
    let matchEnd = -1;
    let unknownEnd = -1;
    while (i < tokens.length) {
      const token = tokens[i];
      const freed = FREE_FROM.get(token);
      if (freed) {
        for (const tag of freed) free.add(tag);
        i += 1;
        continue;
      }
      let size = Math.min(this.longest, tokens.length - i);
      let found = this.lookup(tokens.slice(i, i + size));
      while (found === undefined && size > 1) {
        size -= 1;
        found = this.lookup(tokens.slice(i, i + size));
      }
      if (found === undefined) {
        const next = tokens[i + 1] ?? '';
        const code = token === 'e' && isDigits(next) && next.length > 2;
        const skipped =
          FILLERS.has(token) || ([...token].length === 1 && !code) || isDigits(token) || /s[iu]z$/.test(token);
        if (skipped || (PART_HEADS.has(token) && matchEnd === i)) {
          if (!skipped) matchEnd = i + 1;
          i += 1;
          continue;
        }
        found = this.infer(token, matchEnd === i);
        if (found === undefined) {
          if (unknownEnd === i) unknown[unknown.length - 1].push(spelled[i]);
          else unknown.push([spelled[i]]);
          unknownEnd = i + 1;
        }
      }
      if (typeof found === 'string') classes.push(found);
      else if (found) {
        matches.push(found);
        matchEnd = i + size;
      }
      i += size;
    }
    const kept =
      matches.length || classes.length
        ? unknown.map((group) => group.filter((word) => !isMisspelledFiller(word))).filter((group) => group.length)
        : unknown;
    if (free.size)
      matches = matches.map((m) => ({ ...m, tags: mapTags(m.tags, (t, c) => (free.has(t) ? 'may_contain' : c)) }));
    return { matches, classes, unknown: kept.map((group) => group.join(' ')) };
  }

  suggest(text: string): string | null {
    const key = keyOf(text);
    if (key.length < 4) return null;
    const found = closestMatch(key, this.names.keys(), SUGGESTION_CUTOFF);
    return found === null ? null : this.names.get(found)!;
  }

  isAllergenic(text: string): boolean {
    const { matches } = this.match(text);
    return (
      matches.length > 0 &&
      matches.every((m) => Object.keys(m.tags).some((t) => ALLERGEN_TAGS.has(t) || t in POSSIBLE_TAGS))
    );
  }
}

function searchFrom(pattern: RegExp, text: string, start: number): RegExpExecArray | null {
  pattern.lastIndex = start;
  const found = pattern.exec(text);
  pattern.lastIndex = 0;
  return found;
}

function selectSections(text: string): string {
  const plain = folded(text);
  const header = HEADER.exec(plain);
  const headerStart = header ? header.index : 0;
  const start = header ? header.index + header[0].length : 0;
  const end = searchFrom(STOP, plain, start)?.index ?? text.length;
  if (!text.slice(start, end).trim()) return text;
  const kept = [text.slice(start, end).trim()];
  for (const [low, high] of [
    [0, headerStart],
    [end, text.length],
  ])
    for (const m of plain.slice(low, high).matchAll(KEPT))
      kept.push(text.slice(low + m.index, low + m.index + m[0].length).trim());
  return kept.join('. ');
}

function joinLines(text: string): string {
  const lines = text
    .split(LINE_BREAK)
    .map((line) => line.trim())
    .filter(Boolean);
  if (lines.length > 1 && !/[,;]/.test(text)) return lines.join(', ');
  let joined = '';
  for (const line of lines) {
    const closed = joined && !',;:.(['.includes(joined.slice(-1));
    const separator = closed && /^\p{Lu}/u.test(line) && ANY_VERB.test(folded(line)) ? '. ' : ' ';
    joined += (joined ? separator : '') + line;
  }
  return joined;
}

function clean(raw: string): string {
  const text = selectSections(raw.normalize('NFC').replace(HYPHEN_BREAK, ''));
  return joinLines(text)
    .replace(CODE_LIST, '$1, E')
    .replace(PERCENT, ' ')
    .replace(/[*†‡®™]/g, ' ')
    .trim();
}

function isSeparator(text: string, i: number): boolean {
  const char = text[i];
  if (';•·|'.includes(char)) return true;
  if (!',.'.includes(char)) return false;
  return !(i > 0 && i < text.length - 1 && isDigits(text[i - 1]) && isDigits(text[i + 1]));
}

function chunkStart(text: string, verbStart: number, previousEnd: number): number {
  let depth = 0;
  for (let i = verbStart - 1; i >= previousEnd; i--) {
    if (CLOSE.includes(text[i])) depth += 1;
    else if (OPEN.includes(text[i])) {
      if (depth === 0) return i + 1;
      depth -= 1;
    } else if (depth === 0 && (text[i] === ':' || (text[i] === '.' && isSeparator(text, i)))) return i + 1;
  }
  return previousEnd;
}

const hasItems = (text: string) => tokensOf(keyOf(text)).some((t) => !FILLERS.has(t) && !isDigits(t));

function statementKinds(text: string, matcher: LabelMatcher): Kind[] {
  const plain = folded(text);
  const kinds: Kind[] = new Array(text.length).fill('ingredient');
  let previousEnd = 0;
  for (const m of plain.matchAll(DECLARATION)) {
    const end = m.index + m[0].length;
    kinds.fill('declared', end - m[1].length, end);
  }
  for (const verb of plain.matchAll(VERB)) {
    const verbStart = verb.index;
    const verbEnd = verbStart + verb[0].length;
    const start = chunkStart(text, verbStart, previousEnd);
    const chunk = text.slice(start, verbStart);
    const marker = searchFrom(TRACE_MARKER, plain.slice(0, verbStart), start);
    kinds.fill('skip', verbStart, verbEnd);
    previousEnd = verbEnd;
    const kind: Kind = marker || verb[1] !== undefined ? 'trace' : verb[2] !== undefined ? 'free' : 'declared';
    let span: number;
    if (marker && hasItems(text.slice(marker.index + marker[0].length, verbStart))) span = marker.index;
    else {
      const pieces = chunk.split(/[,;()[\]]/).filter(hasItems);
      if (start > 0 && pieces.length && pieces.every((piece) => matcher.isAllergenic(piece))) span = start;
      else if (kind === 'declared') continue;
      else span = start + Math.max(chunk.lastIndexOf(','), chunk.lastIndexOf(';')) + 1;
    }
    kinds.fill(kind, span, verbStart);
  }
  return kinds;
}

function segments(text: string, kinds: Kind[]): Node[] {
  const nodes: Node[] = [];
  const stack: (number | null)[] = [];
  let colon: number | null = null;
  let buffer = '';
  let kind: Kind = 'ingredient';
  let last: number | null = null;

  const flush = (): boolean => {
    const filled = HAS_LETTER.test(buffer) && kind !== 'skip' && kind !== 'free';
    if (filled) {
      nodes.push({ text: squeeze(buffer), kind, parent: colon ?? stack[stack.length - 1] ?? null });
      last = nodes.length - 1;
    }
    buffer = '';
    return filled;
  };

  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (kinds[i] !== kind) {
      flush();
      kind = kinds[i];
    }
    if (OPEN.includes(char)) {
      flush();
      stack.push(last);
      colon = null;
    } else if (CLOSE.includes(char)) {
      flush();
      colon = null;
      if (stack.length) last = stack.pop()!;
    } else if (char === ':') {
      colon = flush() ? last : null;
    } else if (isSeparator(text, i)) {
      flush();
      colon = null;
      last = null;
    } else buffer += char;
  }
  flush();
  return nodes;
}

function isSentence(text: string): boolean {
  const tokens = tokensOf(keyOf(text));
  return tokens.length > 1 && SENTENCE_END.test(tokens[tokens.length - 1]);
}

function merged(entries: LabelEntry[]): LabelEntry[] {
  const result = new Map<string, LabelEntry>();
  for (const entry of entries) {
    const key = JSON.stringify([entry.name, entry.kind, entry.trace, entry.declared, entry.inferred]);
    const first = result.get(key);
    if (!first) {
      result.set(key, entry);
      continue;
    }
    const tags = { ...first.tags };
    for (const [tag, certainty] of Object.entries(entry.tags))
      if (certainty === 'contains' || !(tag in tags)) tags[tag] = certainty;
    result.set(key, { ...first, tags });
  }
  return [...result.values()];
}

const EMPTY = {
  trace: false,
  declared: false,
  tags: {},
  ingredient: null,
  role: null,
  inferred: false,
  suggestion: null,
};

export function parseLabel(raw: string, matcher: LabelMatcher): LabelEntry[] {
  const text = clean(raw);
  const nodes = segments(text, statementKinds(text, matcher));
  const found = nodes.map((n) => matcher.match(n.text, n.parent === null ? '' : nodes[n.parent].text));
  const entries: LabelEntry[] = [];
  nodes.forEach((node, i) => {
    const { matches, classes, unknown } = found[i];
    const trace = node.kind === 'trace';
    const declared = node.kind === 'declared';
    const origins = found.filter((r, c) => nodes[c].parent === i && (r.matches.length || r.unknown.length));
    const resolved = origins.length > 0 && !origins.some((r) => r.unknown.length);
    const parent = node.parent === null ? null : found[node.parent];
    const role =
      (classes.length ? classes : (parent?.classes ?? [])).find((name) => !GROUP_NAMES.includes(name)) ?? null;
    const labelsParent = parent !== null && (parent.matches.length > 0 || parent.unknown.length > 0);
    const carried = parent !== null && parent.matches.some((m) => GLUTEN_EXEMPT.includes(m.name));
    for (const match of matches) {
      let tags = { ...match.tags };
      if (resolved)
        for (const possible of Object.keys(tags).filter((t) => t in POSSIBLE_TAGS)) {
          delete tags[possible];
          for (const target of POSSIBLE_TAGS[possible]) if (tags[target] === 'may_contain') delete tags[target];
        }
      if (carried && GLUTEN_EXEMPT_ORIGINS.includes(match.name)) delete tags.gluten;
      if (trace || declared) {
        tags = Object.fromEntries(Object.entries(tags).filter(([tag]) => ALLERGEN_TAGS.has(tag)));
        if (trace) tags = mapTags(tags, () => 'may_contain');
      }
      entries.push({ ...EMPTY, ...match, kind: 'ingredient', trace, declared, tags, role });
    }
    if (trace || declared) return;
    if (classes.length && !matches.length && !unknown.length && !origins.length && !labelsParent)
      entries.push({ ...EMPTY, name: classes[0], kind: 'class' });
    if (!matches.length && !classes.length && isSentence(node.text)) return;
    for (const part of unknown) {
      const name = !matches.length && !classes.length && unknown.length === 1 ? node.text : part;
      entries.push({ ...EMPTY, name, kind: 'unknown', role, suggestion: matcher.suggest(name) });
    }
  });
  return merged(entries);
}
