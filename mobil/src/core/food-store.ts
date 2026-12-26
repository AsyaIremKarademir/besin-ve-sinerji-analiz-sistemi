import { type Database, loadOnce } from './database';

export type Nutrient = { code: string; name: string; unit: string };
export type NutrientValue = { amount: number | null; status: string };
export type Certainty = 'contains' | 'may_contain';
export type LabelTag = { tag: string; certainty: Certainty; share: number };
export type Threshold = { high_above: number; portion_high_above: number; low_max: number };
export type Reference = { amount: number; applies_to: string; source_id: number; note: string | null };
export type References = Map<string, Map<string, Reference>>;
export type Trigger = {
  all?: Trigger[];
  any?: Trigger[];
  tag?: string;
  nutrient?: string;
  profile?: 'age' | 'sex' | 'life_stage' | 'diet_pattern' | 'goal' | 'activity_level';
  health_context_any?: string[];
  min?: number;
  max?: number;
  in?: string[];
};
export type PairRule = {
  id: string;
  component_a: string;
  component_b: string;
  direction: string;
  type_label: string;
  trigger: Trigger;
  effect_text: string;
  limitation_text: string | null;
  suggestion_text: string | null;
  evidence_level: string;
  source_ids: number[];
};

async function byFood<T extends { id: number }>(
  db: Database,
  source: string,
  ids: number[],
): Promise<Map<number, T[]>> {
  const unique = [...new Set(ids)];
  const found = new Map<number, T[]>(unique.map((id) => [id, []]));
  if (!unique.length) return found;
  const marks = unique.map(() => '?').join(', ');
  for (const row of await db.getAllAsync<T>(`${source} WHERE food_id IN (${marks})`, unique))
    found.get(row.id)!.push(row);
  return found;
}

const mapValues = <K, V, R>(map: Map<K, V>, change: (value: V) => R) =>
  new Map([...map].map(([key, value]): [K, R] => [key, change(value)]));

export const listNutrients = loadOnce((db) =>
  db.getAllAsync<Nutrient>('SELECT code, name, unit FROM Nutrient ORDER BY nutrient_id', []),
);

export async function nutrientsOf(db: Database, ids: number[]): Promise<Map<number, Map<string, NutrientValue>>> {
  const rows = await byFood<NutrientValue & { id: number; code: string }>(
    db,
    `SELECT food_id AS id, code, amount_per_100g AS amount, status
     FROM FoodNutrient JOIN Nutrient USING (nutrient_id)`,
    ids,
  );
  return mapValues(rows, (items) => new Map(items.map((r) => [r.code, r])));
}

export async function tagsOf(db: Database, ids: number[]): Promise<Map<number, string[]>> {
  const rows = await byFood<{ id: number; tag: string }>(db, 'SELECT food_id AS id, tag FROM FoodTag', ids);
  return mapValues(rows, (items) => items.map((r) => r.tag).sort());
}

export async function allergensOf(db: Database, ids: number[]): Promise<Map<number, Map<string, Certainty>>> {
  const rows = await byFood<{ id: number; allergen: string; certainty: Certainty }>(
    db,
    'SELECT food_id AS id, allergen, certainty FROM FoodAllergen',
    ids,
  );
  return mapValues(rows, (items) => new Map(items.map((r) => [r.allergen, r.certainty])));
}

export async function labelTagsOf(db: Database, ids: number[]): Promise<Map<number, Map<string, LabelTag>>> {
  const rows = await byFood<LabelTag & { id: number }>(
    db,
    'SELECT food_id AS id, tag, certainty, share FROM FoodLabelTag',
    ids,
  );
  return mapValues(rows, (items) => new Map(items.map((r) => [r.tag, r])));
}

export const labelTagNames = loadOnce(async (db) => {
  const rows = await db.getAllAsync<{ code: string; name: string }>('SELECT code, name FROM LabelTag', []);
  return new Map(rows.map((r) => [r.code, r.name]));
});

export const listThresholds = loadOnce(async (db) => {
  const rows = await db.getAllAsync<Threshold & { code: string }>(
    'SELECT code, high_above, portion_high_above, low_max FROM LabelThreshold',
    [],
  );
  return new Map(rows.map((r) => [r.code, r]));
});

export async function referencesFor(db: Database, sex: string, age: number, lifeStage: string): Promise<References> {
  const rows = await db.getAllAsync<Reference & { code: string; ref_type: string }>(
    `SELECT code, ref_type, amount, applies_to, source_id, note
     FROM NutrientReference JOIN Nutrient USING (nutrient_id)
     WHERE sex = ? AND life_stage = ? AND age_min <= ? AND (age_max IS NULL OR age_max >= ?)`,
    [sex, lifeStage, age, age],
  );
  const found: References = new Map();
  for (const row of rows) {
    const types = found.get(row.code) ?? new Map<string, Reference>();
    found.set(row.code, types.set(row.ref_type, row));
  }
  return found;
}

export const listPairRules = loadOnce(async (db) => {
  const sources = await db.getAllAsync<{ rule_id: string; source_id: number }>(
    'SELECT rule_id, source_id FROM RuleSource ORDER BY rule_id, source_id',
    [],
  );
  const rows = await db.getAllAsync<Omit<PairRule, 'trigger' | 'source_ids'> & { trigger: string }>(
    `SELECT rule_id AS id, component_a, component_b, direction, type_label, trigger_condition AS trigger, effect_text,
     limitation_text, suggestion_text, evidence_level FROM InteractionRule WHERE status = 'active'
     ORDER BY CAST(substr(rule_id, 2) AS INTEGER)`,
    [],
  );
  return rows.map((row): PairRule => ({
    ...row,
    trigger: JSON.parse(row.trigger) as Trigger,
    source_ids: sources.filter((s) => s.rule_id === row.id).map((s) => s.source_id),
  }));
});
