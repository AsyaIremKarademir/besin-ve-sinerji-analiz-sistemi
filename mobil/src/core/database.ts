import type { SQLiteDatabase } from 'expo-sqlite';

export type Value = string | number | null;

export type Database = {
  getAllAsync<T>(source: string, params: Value[]): Promise<T[]>;
  getFirstAsync<T>(source: string, params: Value[]): Promise<T | null>;
  runAsync(source: string, params: Value[]): Promise<{ changes: number; lastInsertRowId: number }>;
  withTransactionAsync: SQLiteDatabase['withTransactionAsync'];
};

export type Databases = { catalog: Database; user: Database };

export function loadOnce<T>(load: (db: Database) => Promise<T>): (db: Database) => Promise<T> {
  const loaded = new WeakMap<Database, Promise<T>>();
  return (db) => {
    let value = loaded.get(db);
    if (!value) {
      value = load(db);
      value.catch(() => loaded.delete(db));
      loaded.set(db, value);
    }
    return value;
  };
}
