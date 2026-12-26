type Block = [aLow: number, aHigh: number, bLow: number, bHigh: number];

const AUTOJUNK_LENGTH = 200;

const ratioOf = (matches: number, total: number) => (total ? (2 * matches) / total : 1);

function count(text: string): Map<string, number> {
  const counts = new Map<string, number>();
  for (const letter of text) counts.set(letter, (counts.get(letter) ?? 0) + 1);
  return counts;
}

function positions(text: string): Map<string, number[]> {
  const found = new Map<string, number[]>();
  for (let i = 0; i < text.length; i++) {
    const list = found.get(text[i]);
    if (list) list.push(i);
    else found.set(text[i], [i]);
  }
  if (text.length >= AUTOJUNK_LENGTH) {
    const limit = Math.floor(text.length / 100) + 1;
    for (const [letter, list] of found) if (list.length > limit) found.delete(letter);
  }
  return found;
}

function matchingLetters(a: string, b: string, inB: Map<string, number[]>): number {
  let total = 0;
  const queue: Block[] = [[0, a.length, 0, b.length]];
  while (queue.length) {
    const [aLow, aHigh, bLow, bHigh] = queue.pop()!;
    let [bestA, bestB, size] = [aLow, bLow, 0];
    let lengths = new Map<number, number>();
    for (let i = aLow; i < aHigh; i++) {
      const next = new Map<number, number>();
      for (const j of inB.get(a[i]) ?? []) {
        if (j < bLow) continue;
        if (j >= bHigh) break;
        const run = (lengths.get(j - 1) ?? 0) + 1;
        next.set(j, run);
        if (run > size) [bestA, bestB, size] = [i - run + 1, j - run + 1, run];
      }
      lengths = next;
    }
    while (bestA > aLow && bestB > bLow && a[bestA - 1] === b[bestB - 1]) {
      bestA--;
      bestB--;
      size++;
    }
    while (bestA + size < aHigh && bestB + size < bHigh && a[bestA + size] === b[bestB + size]) size++;
    if (!size) continue;
    total += size;
    if (aLow < bestA && bLow < bestB) queue.push([aLow, bestA, bLow, bestB]);
    if (bestA + size < aHigh && bestB + size < bHigh) queue.push([bestA + size, aHigh, bestB + size, bHigh]);
  }
  return total;
}

export function similarity(a: string, b: string): number {
  return ratioOf(matchingLetters(a, b, positions(b)), a.length + b.length);
}

export function closeMatches(word: string, candidates: Iterable<string>, cutoff: number, limit: number): string[] {
  const letters = count(word);
  const inWord = positions(word);
  const found: { candidate: string; ratio: number }[] = [];
  for (const candidate of candidates) {
    const total = candidate.length + word.length;
    if (ratioOf(Math.min(candidate.length, word.length), total) < cutoff) continue;
    let shared = 0;
    for (const [letter, times] of count(candidate)) shared += Math.min(times, letters.get(letter) ?? 0);
    if (ratioOf(shared, total) < cutoff) continue;
    const ratio = ratioOf(matchingLetters(candidate, word, inWord), total);
    if (ratio >= cutoff) found.push({ candidate, ratio });
  }
  return found
    .sort((a, b) => b.ratio - a.ratio || (a.candidate < b.candidate ? 1 : -1))
    .slice(0, limit)
    .map(({ candidate }) => candidate);
}

export function closestMatch(word: string, candidates: Iterable<string>, cutoff: number): string | null {
  return closeMatches(word, candidates, cutoff, 1)[0] ?? null;
}
