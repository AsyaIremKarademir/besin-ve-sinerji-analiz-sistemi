import type { SQLiteDatabase } from 'expo-sqlite';

export type Value = string | number | null;

export type Database = {
  getAllAsync<T>(source: string, params: Value[]): Promise<T[]>;
  getFirstAsync<T>(source: string, params: Value[]): Promise<T | null>;
  runAsync(source: string, params: Value[]): Promise<{ changes: number; lastInsertRowId: number }>;
  withTransactionAsync: SQLiteDatabase['withTransactionAsync'];
};

export type Databases = { catalog: Database; user: Database };
