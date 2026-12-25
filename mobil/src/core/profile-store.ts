import type { Allergy, ProfileInput } from '@/api/types';

import type { Database, Value } from './database';
import { ApiError } from './errors';

const FIELDS = [
  'display_name',
  'age',
  'sex',
  'life_stage',
  'height_cm',
  'weight_kg',
  'activity_level',
  'diet_pattern',
  'goal',
  'health_context',
] as const;

export type StoredProfile = ProfileInput & { id: number };

type Row = Pick<StoredProfile, 'id' | (typeof FIELDS)[number]>;

const missing = () => new ApiError('Profil bulunamadı. Silinmiş olabilir.', 404);

async function complete(db: Database, row: Row): Promise<StoredProfile> {
  const conditions = await db.getAllAsync<{ code: string }>(
    'SELECT condition_code AS code FROM UserCondition WHERE user_id = ? ORDER BY condition_code',
    [row.id],
  );
  const allergies = await db.getAllAsync<Allergy>(
    'SELECT allergen, kind, note FROM UserAllergy WHERE user_id = ? ORDER BY allergen',
    [row.id],
  );
  return { ...row, conditions: conditions.map((c) => c.code), allergies: allergies.map((a) => ({ ...a })) };
}

export async function getProfile(db: Database, id: number): Promise<StoredProfile> {
  const row = await db.getFirstAsync<Row>(
    `SELECT user_id AS id, ${FIELDS.join(', ')} FROM UserProfile WHERE user_id = ?`,
    [id],
  );
  if (!row) throw missing();
  return complete(db, row);
}

export async function listProfiles(db: Database): Promise<StoredProfile[]> {
  const rows = await db.getAllAsync<Row>(
    `SELECT user_id AS id, ${FIELDS.join(', ')} FROM UserProfile ORDER BY user_id`,
    [],
  );
  const profiles: StoredProfile[] = [];
  for (const row of rows) profiles.push(await complete(db, row));
  return profiles;
}

export async function storeProfile(db: Database, profile: ProfileInput, id?: number): Promise<StoredProfile> {
  const values: Value[] = FIELDS.map((field) => profile[field]);
  let userId = id;
  await db.withTransactionAsync(async () => {
    if (id === undefined) {
      const added = await db.runAsync(
        `INSERT INTO UserProfile (${FIELDS.join(', ')}) VALUES (${FIELDS.map(() => '?').join(', ')})`,
        values,
      );
      userId = added.lastInsertRowId;
    } else {
      const updated = await db.runAsync(
        `UPDATE UserProfile SET ${FIELDS.map((field) => `${field} = ?`).join(', ')} WHERE user_id = ?`,
        [...values, id],
      );
      if (!updated.changes) throw missing();
      await db.runAsync('DELETE FROM UserAllergy WHERE user_id = ?', [id]);
      await db.runAsync('DELETE FROM UserCondition WHERE user_id = ?', [id]);
    }
    for (const a of profile.allergies)
      await db.runAsync('INSERT INTO UserAllergy (user_id, allergen, kind, note) VALUES (?, ?, ?, ?)', [
        userId!,
        a.allergen,
        a.kind,
        a.note,
      ]);
    for (const code of profile.conditions)
      await db.runAsync('INSERT INTO UserCondition (user_id, condition_code) VALUES (?, ?)', [userId!, code]);
  });
  return getProfile(db, userId!);
}

export async function removeProfile(db: Database, id: number): Promise<void> {
  const removed = await db.runAsync('DELETE FROM UserProfile WHERE user_id = ?', [id]);
  if (!removed.changes) throw missing();
}
