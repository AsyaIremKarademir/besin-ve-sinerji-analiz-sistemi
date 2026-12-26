import { MEAL_TEXT_MAX_LENGTH, type MealParse, type ParsedItem } from './meal-parser';
import { fold, normalize } from './normalize';

type Group = ParsedItem[];

function groups(items: ParsedItem[]): Group[] {
  const found: Group[] = [];
  for (const item of items) {
    if (item.leads || !found.length) found.push([item]);
    else found.at(-1)!.push(item);
  }
  return found;
}

const sameFood = (a: Group, b: Group) =>
  a.length === b.length && a.every((item, i) => item.foodId !== null && item.foodId === b[i].foodId);

const samePortion = (a: Group, b: Group) => sameFood(a, b) && a.every((item, i) => item.grams === b[i].grams);

function isFilledBy(old: Group, fresh: Group): boolean {
  const [lead] = old;
  if (lead.foodId === null) return lead.candidates.some((c) => c.id === fresh[0].foodId);
  return lead.grams === null && sameFood(old, fresh);
}

const key = (text: string) => fold(normalize(text));

function withoutRepeats(old: Group[], added: Group[], change: MealParse, mentioned: Set<number>): Group[] {
  const said = key(change.rawText);
  const fresh = added.filter(
    ([lead], i) =>
      (lead.foodId !== null && mentioned.has(lead.foodId)) ||
      (lead.written && said.includes(key(lead.written))) ||
      !old.some((o) => samePortion(added[i], o)),
  );
  return fresh.length ? fresh : added;
}

export function fillsMissingAmount(previous: MealParse, change: MealParse): boolean {
  const added = groups(change.items);
  return groups(previous.items).some((old) => added.some((fresh) => isFilledBy(old, fresh)));
}

export function repeatsWholeMeal(previous: MealParse, change: MealParse, mentioned: Set<number>): boolean {
  const old = groups(previous.items).filter(([lead]) => lead.grams !== null);
  const added = groups(change.items);
  return old.length > 0 && added.length - withoutRepeats(old, added, change, mentioned).length === old.length;
}

export function mergeMeals(previous: MealParse, change: MealParse, mentioned: Set<number>): MealParse {
  const merged = groups(previous.items);
  for (const group of withoutRepeats(merged, groups(change.items), change, mentioned)) {
    const spot = merged.findIndex((old) => isFilledBy(old, group));
    if (spot < 0) merged.push(group);
    else merged[spot] = group;
  }
  return {
    rawText: [...`${previous.rawText}, ${change.rawText}`].slice(0, MEAL_TEXT_MAX_LENGTH).join('').trim(),
    mealTime: previous.mealTime === 'unknown' ? change.mealTime : previous.mealTime,
    items: merged.flat(),
    unrecognized: [...new Set([...previous.unrecognized, ...change.unrecognized])],
  };
}
