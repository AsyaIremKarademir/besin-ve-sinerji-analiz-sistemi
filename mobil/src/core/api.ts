import type { Option, Options, Profile, ProfileDetails, ProfileInput, SavedProfile } from '@/api/types';

import { activeCodes, conditionsInNote, type HealthCondition, listConditions, PREGNANCY } from './conditions';
import type { Databases } from './database';
import { ApiError } from './errors';
import { capitalize } from './format';
import {
  ACTIVITY_EXAMPLES,
  ACTIVITY_LABELS,
  AGE_RANGE,
  ALLERGEN_LABELS,
  DIET_LABELS,
  estimateEnergy,
  GOAL_LABELS,
  HEIGHT_CM_RANGE,
  LIFE_STAGE_LABELS,
  SEX_LABELS,
  validateProfile,
  WEIGHT_KG_RANGE,
} from './profile';
import { getProfile, listProfiles, removeProfile, type StoredProfile, storeProfile } from './profile-store';

export const DISCLAIMER =
  'Bu uygulama genel beslenme bilgisi verir; tanı veya tedavi önerisi değildir. ' +
  'Sağlık durumunla ilgili kararlar için hekimine veya diyetisyenine danış.';
const CONDITION_NOTE =
  'Öğünlerin bu kurallarla karşılaştırılır. Uyarı çıkmaması gıdanın senin için kesin güvenli olduğunu göstermez; ' +
  'paketli ürünlerde etiketi de kontrol et.';

const toOptions = (labels: Record<string, string>): Option[] =>
  Object.entries(labels).map(([code, name]) => ({ code, name }));

const toProfile = (stored: StoredProfile, conditions: HealthCondition[]): Profile => ({
  ...stored,
  note_conditions: conditionsInNote(conditions, stored).map((c) => c.name),
});

export async function options({ catalog }: Databases): Promise<Options> {
  const conditions = await listConditions(catalog);
  return {
    sexes: toOptions(SEX_LABELS),
    life_stages: toOptions(LIFE_STAGE_LABELS),
    activity_levels: toOptions(ACTIVITY_LABELS).map((o) => ({ ...o, example: ACTIVITY_EXAMPLES[o.code] })),
    diet_patterns: toOptions(DIET_LABELS),
    goals: toOptions(GOAL_LABELS),
    allergens: toOptions(ALLERGEN_LABELS).map((o) => ({ ...o, name: capitalize(o.name) })),
    conditions: conditions
      .filter((c) => c.code !== PREGNANCY)
      .map(({ code, name, kind, summary }) => ({ code, name, kind, summary })),
    disclaimer: DISCLAIMER,
    ranges: { age: AGE_RANGE, height_cm: HEIGHT_CM_RANGE, weight_kg: WEIGHT_KG_RANGE },
  };
}

export async function profiles({ catalog, user }: Databases): Promise<Profile[]> {
  const conditions = await listConditions(catalog);
  return (await listProfiles(user)).map((stored) => toProfile(stored, conditions));
}

export async function saveProfile(
  { catalog, user }: Databases,
  input: ProfileInput,
  id?: number,
): Promise<SavedProfile> {
  if (id !== undefined) await getProfile(user, id);
  const conditions = await listConditions(catalog);
  const { profile, errors, warnings } = validateProfile(input);
  if (profile.conditions.some((code) => !conditions.some((c) => c.code === code)))
    errors.conditions = 'Listede olmayan bir sağlık durumu seçildi.';
  if (Object.keys(errors).length) throw new ApiError(Object.values(errors).join(' '), 422);
  return { profile: toProfile(await storeProfile(user, profile, id), conditions), warnings };
}

export async function details({ catalog, user }: Databases, id: number): Promise<ProfileDetails> {
  const profile = await getProfile(user, id);
  const codes = activeCodes(profile);
  const active = (await listConditions(catalog)).filter((c) => codes.includes(c.code));
  const rows = await catalog.getAllAsync<{ id: number; title: string; url: string | null }>(
    'SELECT source_id AS id, title, url FROM Source',
    [],
  );
  const sources = new Map(rows.map(({ id: sourceId, title, url }) => [sourceId, { title, url }]));
  return {
    energy: estimateEnergy(profile),
    conditions: {
      items: active.map((c) => ({
        name: c.name,
        summary: c.summary,
        sources: c.source_ids.flatMap((sourceId) => sources.get(sourceId) ?? []),
      })),
      note: active.length ? CONDITION_NOTE : null,
    },
  };
}

export async function deleteProfile({ user }: Databases, id: number): Promise<{ ok: true }> {
  await removeProfile(user, id);
  return { ok: true };
}
