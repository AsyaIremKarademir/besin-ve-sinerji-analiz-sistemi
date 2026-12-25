import type {
  LabelResult,
  Option,
  Options,
  Profile,
  ProfileDetails,
  ProfileInput,
  SavedProfile,
  Warning,
} from '@/api/types';

import { activeCodes, conditionsInNote, type HealthCondition, listConditions, PREGNANCY } from './conditions';
import type { Databases } from './database';
import { ApiError } from './errors';
import { capitalize } from './format';
import { analyzeLabel, type Reason, STATUS_LABELS, VERDICT_TEXTS } from './label-rules';
import { citation, labelBook, listExplanations, listSources, sourceLink } from './label-store';
import { fold, squeeze, turkishLower } from './normalize';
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

const SAFETY_NOTE =
  '“Sorun görünmüyor” ürünün kesin güvenli olduğu anlamına gelmez, yalnızca kayıtlarımızda uyarı çıkmadığını ' +
  'gösterir. Alerjin veya çölyağın varsa paketin üzerindeki uyarıları da mutlaka oku.';
const MAX_TERMS = 15;
const MAX_TERM_LENGTH = 60;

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
  const sources = new Map((await listSources(catalog)).map((s) => [s.id, { title: s.title, url: s.url }]));
  return {
    energy: estimateEnergy(profile),
    conditions: {
      items: active.map((c) => ({
        name: c.name,
        summary: c.summary,
        sources: [...new Set(c.rules.map((r) => r.source_id))].flatMap((sourceId) => sources.get(sourceId) ?? []),
      })),
      note: active.length ? CONDITION_NOTE : null,
    },
  };
}

export async function deleteProfile({ user }: Databases, id: number): Promise<{ ok: true }> {
  await removeProfile(user, id);
  return { ok: true };
}

export function prepareTerms(terms: string[]): string[] {
  const usable = terms.map(squeeze).filter((term) => {
    const length = [...term].length;
    return length > 2 && length <= MAX_TERM_LENGTH && !fold(turkishLower(term)).includes('okunamad');
  });
  return [...new Set(usable)].slice(0, MAX_TERMS);
}

const toWarning = (reason: Reason): Warning => ({
  kind: reason.kind,
  severity: reason.severity,
  message: capitalize(reason.message),
  ingredients: reason.foods.map(capitalize),
  source_ids: reason.source_ids,
});

export async function checkLabel({ catalog, user }: Databases, profileId: number, raw: string): Promise<LabelResult> {
  const text = raw.trim();
  if (!text) throw new ApiError('Önce içindekiler listesini yaz.', 422);
  const profile = await getProfile(user, profileId);
  const conditions = await listConditions(catalog);
  const result = analyzeLabel(text, profile, await labelBook(catalog), conditions, await listExplanations(user));
  const unknown = result.findings.filter((f) => f.entry.kind === 'unknown');
  return {
    verdict: result.verdict,
    verdict_label: STATUS_LABELS[result.verdict],
    verdict_text: VERDICT_TEXTS[result.verdict],
    personalized: activeCodes(profile).length > 0 || profile.allergies.length > 0,
    note_conditions: conditionsInNote(conditions, profile).map((c) => c.name),
    findings: result.findings.map((f) => ({
      name: capitalize(f.entry.name),
      status: f.status,
      status_label: STATUS_LABELS[f.status],
      description: f.description,
      reasons: f.reasons.map(toWarning),
      trace: f.entry.trace,
      explained_by_ai: f.entry.kind === 'explained',
    })),
    warnings: result.warnings.map(toWarning),
    favors: result.favors.map(toWarning),
    unknown_count: unknown.length,
    unasked: prepareTerms(unknown.filter((f) => !f.asked).map((f) => f.entry.name)),
    unchecked_nutrients: result.unchecked,
    sources: (await listSources(catalog))
      .filter((s) => result.source_ids.has(s.id))
      .map((s) => ({ id: s.id, citation: citation(s), url: sourceLink(s) })),
    safety_note: SAFETY_NOTE,
  };
}
