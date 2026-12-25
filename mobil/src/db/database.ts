import { importDatabaseFromAssetAsync, openDatabaseAsync, type SQLiteDatabase } from 'expo-sqlite';

import catalogAsset from '@/assets/data/katalog.db';

import { CATALOG_VERSION } from './catalog-version';
import { USER_MIGRATIONS } from './user-schema';

const CATALOG_NAME = 'katalog.db';
const USER_NAME = 'kullanici.db';

export type Databases = { catalog: SQLiteDatabase; user: SQLiteDatabase };
export type CatalogSummary = { foods: number; ingredients: number; conditions: number; rules: number };

let opening: Promise<Databases> | null = null;

async function versionOf(db: SQLiteDatabase): Promise<number> {
  const row = await db.getFirstAsync<{ user_version: number }>('PRAGMA user_version');
  return row?.user_version ?? 0;
}

async function openCatalog(): Promise<SQLiteDatabase> {
  let db = await openDatabaseAsync(CATALOG_NAME);
  if ((await versionOf(db)) !== CATALOG_VERSION) {
    await db.closeAsync();
    await importDatabaseFromAssetAsync(CATALOG_NAME, { assetId: catalogAsset, forceOverwrite: true });
    db = await openDatabaseAsync(CATALOG_NAME);
    const version = await versionOf(db);
    if (version !== CATALOG_VERSION) {
      await db.closeAsync();
      throw new Error(`Katalog sürümü ${version}, beklenen ${CATALOG_VERSION}`);
    }
  }
  await db.execAsync('PRAGMA query_only = ON');
  return db;
}

async function openUser(): Promise<SQLiteDatabase> {
  const db = await openDatabaseAsync(USER_NAME);
  await db.execAsync('PRAGMA foreign_keys = ON');
  for (let version = await versionOf(db); version < USER_MIGRATIONS.length; version++) {
    await db.withTransactionAsync(async () => {
      await db.execAsync(USER_MIGRATIONS[version]);
      await db.execAsync(`PRAGMA user_version = ${version + 1}`);
    });
  }
  return db;
}

async function openBoth(): Promise<Databases> {
  const catalog = await openCatalog();
  try {
    return { catalog, user: await openUser() };
  } catch (e) {
    await catalog.closeAsync();
    throw e;
  }
}

export function databases(): Promise<Databases> {
  opening ??= openBoth().catch((e) => {
    opening = null;
    throw e;
  });
  return opening;
}

export async function catalogSummary(): Promise<CatalogSummary> {
  const { catalog } = await databases();
  const row = await catalog.getFirstAsync<CatalogSummary>(
    `SELECT (SELECT count(*) FROM Food) AS foods,
            (SELECT count(*) FROM LabelIngredient) AS ingredients,
            (SELECT count(*) FROM HealthCondition) AS conditions,
            (SELECT count(*) FROM InteractionRule) + (SELECT count(*) FROM ConditionRule) AS rules`,
  );
  if (!row) throw new Error('Katalog okunamadı');
  return row;
}
