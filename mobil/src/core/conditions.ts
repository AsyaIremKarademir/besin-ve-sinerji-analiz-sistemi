import type { ProfileInput } from '@/api/types';

import type { Database } from './database';
import { escapeRegExp, fold, normalizeTerm, WORD } from './normalize';

export const PREGNANCY = 'pregnancy';

export type HealthCondition = {
  code: string;
  name: string;
  kind: string;
  summary: string;
  aliases: string[];
  source_ids: number[];
};

type Subject = Pick<ProfileInput, 'conditions' | 'life_stage' | 'health_context'>;

function collect<T>(rows: { code: string; value: T }[]): Map<string, T[]> {
  const groups = new Map<string, T[]>();
  for (const { code, value } of rows) {
    const group = groups.get(code);
    if (group) group.push(value);
    else groups.set(code, [value]);
  }
  return groups;
}

export async function listConditions(catalog: Database): Promise<HealthCondition[]> {
  const rows = await catalog.getAllAsync<Omit<HealthCondition, 'aliases' | 'source_ids'>>(
    'SELECT code, name, kind, summary FROM HealthCondition ORDER BY rowid',
    [],
  );
  const aliases = collect(
    await catalog.getAllAsync<{ code: string; value: string }>(
      'SELECT condition_code AS code, alias AS value FROM ConditionAlias ORDER BY rowid',
      [],
    ),
  );
  const sources = collect(
    await catalog.getAllAsync<{ code: string; value: number }>(
      'SELECT condition_code AS code, source_id AS value FROM ConditionRule ORDER BY rowid',
      [],
    ),
  );
  return rows.map((row) => ({
    ...row,
    aliases: aliases.get(row.code) ?? [],
    source_ids: [...new Set(sources.get(row.code))],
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
