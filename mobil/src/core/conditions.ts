import type { ProfileInput } from '@/api/types';

import type { Database } from './database';
import { escapeRegExp, fold, normalizeTerm, WORD } from './normalize';

export const PREGNANCY = 'pregnancy';

export type ConditionRule = {
  target_type: string;
  targets: string[];
  level: string;
  message: string;
  source_id: number;
};

export type HealthCondition = {
  code: string;
  name: string;
  kind: string;
  summary: string;
  aliases: string[];
  rules: ConditionRule[];
};

type Subject = Pick<ProfileInput, 'conditions' | 'life_stage' | 'health_context'>;

function collect<T extends { code: string }>(rows: T[]): Map<string, T[]> {
  const groups = new Map<string, T[]>();
  for (const row of rows) {
    const group = groups.get(row.code);
    if (group) group.push(row);
    else groups.set(row.code, [row]);
  }
  return groups;
}

export async function listConditions(catalog: Database): Promise<HealthCondition[]> {
  const rows = await catalog.getAllAsync<Omit<HealthCondition, 'aliases' | 'rules'>>(
    'SELECT code, name, kind, summary FROM HealthCondition ORDER BY rowid',
    [],
  );
  const aliases = collect(
    await catalog.getAllAsync<{ code: string; value: string }>(
      'SELECT condition_code AS code, alias AS value FROM ConditionAlias ORDER BY rowid',
      [],
    ),
  );
  const targets = collect(
    await catalog.getAllAsync<{ code: string; target: string }>(
      'SELECT rule_id AS code, target FROM ConditionRuleTarget ORDER BY rowid',
      [],
    ),
  );
  const rules = collect(
    await catalog.getAllAsync<Omit<ConditionRule, 'targets'> & { code: string; rule_id: string }>(
      `SELECT condition_code AS code, rule_id, target_type, level, message, source_id
       FROM ConditionRule ORDER BY rowid`,
      [],
    ),
  );
  return rows.map((row) => ({
    ...row,
    aliases: (aliases.get(row.code) ?? []).map((a) => a.value),
    rules: (rules.get(row.code) ?? []).map(({ code, rule_id, ...rule }) => ({
      ...rule,
      targets: (targets.get(rule_id) ?? []).map((t) => t.target),
    })),
  }));
}

export function activeCodes(profile: Subject): string[] {
  const codes = profile.conditions.filter((code) => code !== PREGNANCY);
  return profile.life_stage === 'pregnant' ? [...codes, PREGNANCY] : codes;
}

function mentions(text: string, alias: string): boolean {
  const key = fold(normalizeTerm(alias));
  const start = `(?<!${WORD})`;
  let pattern = start + escapeRegExp(key);
  if ([...key].length <= 4) pattern += `(?!${WORD})`;
  else if (key.endsWith('k')) pattern = `${start}${escapeRegExp(key.slice(0, -1))}[kg]`;
  return new RegExp(pattern, 'u').test(text);
}

export function conditionsInNote(conditions: HealthCondition[], profile: Subject): HealthCondition[] {
  const text = fold(normalizeTerm(profile.health_context ?? ''));
  if (!text) return [];
  const active = activeCodes(profile);
  return conditions.filter(
    (c) =>
      !active.includes(c.code) && c.code !== PREGNANCY && [c.name, ...c.aliases].some((alias) => mentions(text, alias)),
  );
}
