import type { Database } from './database';
import type { NewExplanation } from './label-ai';
import { type LabelFunction, type LabelIngredient, LabelMatcher } from './label-text';
import { fold, normalizeTerm } from './normalize';

export type LabelBook = {
  matcher: LabelMatcher;
  functions: Map<string, LabelFunction>;
  tagNames: Map<string, string>;
  tagSources: Map<string, number>;
};
export type Explanation = { recognized: boolean; description: string; tags: string[] };
export type SourceRow = {
  id: number;
  title: string;
  authors: string | null;
  publisher: string | null;
  year: number | null;
  url: string | null;
  doi: string | null;
};

const books = new WeakMap<Database, Promise<LabelBook>>();

async function grouped<K>(db: Database, source: string): Promise<(key: K) => string[]> {
  const groups = new Map<K, string[]>();
  for (const { key, value } of await db.getAllAsync<{ key: K; value: string }>(source, [])) {
    const group = groups.get(key);
    if (group) group.push(value);
    else groups.set(key, [value]);
  }
  return (key) => groups.get(key) ?? [];
}

async function loadBook(db: Database): Promise<LabelBook> {
  const functionAliases = await grouped<string>(
    db,
    'SELECT function_code AS key, alias AS value FROM LabelFunctionAlias ORDER BY rowid',
  );
  const functions = (
    await db.getAllAsync<Omit<LabelFunction, 'aliases'>>(
      'SELECT code, name, description FROM LabelFunction ORDER BY rowid',
      [],
    )
  ).map((row) => ({ ...row, aliases: functionAliases(row.code) }));

  const aliases = await grouped<number>(
    db,
    'SELECT ingredient_id AS key, alias AS value FROM LabelIngredientAlias ORDER BY rowid',
  );
  const tags = await grouped<number>(
    db,
    'SELECT ingredient_id AS key, tag AS value FROM LabelIngredientTag ORDER BY rowid',
  );
  const roles = await grouped<number>(
    db,
    'SELECT ingredient_id AS key, function_code AS value FROM LabelIngredientFunction ORDER BY rowid',
  );
  const rows = await db.getAllAsync<
    Omit<LabelIngredient, 'aliases' | 'tags' | 'functions' | 'permitted'> & { id: number; permitted: number }
  >(
    `SELECT ingredient_id AS id, name, e_code, description, permitted, vegan, vegetarian, source_id, note
     FROM LabelIngredient ORDER BY ingredient_id`,
    [],
  );
  const ingredients = rows.map(({ id, permitted, ...row }) => ({
    ...row,
    permitted: permitted === 1,
    aliases: aliases(id),
    tags: tags(id),
    functions: roles(id),
  }));

  const labelTags = await db.getAllAsync<{ code: string; name: string; source_id: number | null }>(
    'SELECT code, name, source_id FROM LabelTag',
    [],
  );
  return {
    matcher: new LabelMatcher(ingredients, functions),
    functions: new Map(functions.map((f) => [f.name, f])),
    tagNames: new Map(labelTags.map((t) => [t.code, t.name])),
    tagSources: new Map(labelTags.flatMap((t) => (t.source_id === null ? [] : [[t.code, t.source_id]]))),
  };
}

export function labelBook(catalog: Database): Promise<LabelBook> {
  let book = books.get(catalog);
  if (!book) {
    book = loadBook(catalog);
    book.catch(() => books.delete(catalog));
    books.set(catalog, book);
  }
  return book;
}

export const explanationKey = (term: string) => fold(normalizeTerm(term));

export async function listExplanations(user: Database): Promise<Map<string, Explanation>> {
  const rows = await user.getAllAsync<{ key: string; recognized: number; description: string; tags: string }>(
    'SELECT term_key AS key, recognized, description, tags FROM LabelExplanation',
    [],
  );
  return new Map(
    rows.map((r) => [
      r.key,
      { recognized: r.recognized === 1, description: r.description, tags: JSON.parse(r.tags) as string[] },
    ]),
  );
}

export async function saveExplanations(user: Database, explanations: NewExplanation[]): Promise<void> {
  await user.withTransactionAsync(async () => {
    for (const e of explanations) {
      const key = explanationKey(e.term);
      if (!key) continue;
      await user.runAsync(
        `INSERT INTO LabelExplanation (term_key, term, recognized, description, tags, model) VALUES (?, ?, ?, ?, ?, ?)
         ON CONFLICT (term_key) DO UPDATE SET term = excluded.term, recognized = excluded.recognized,
         description = excluded.description, tags = excluded.tags, model = excluded.model,
         created_at = CURRENT_TIMESTAMP`,
        [key, e.term, e.recognized ? 1 : 0, e.description, JSON.stringify(e.tags), e.model],
      );
    }
  });
}

export async function requestsOn(user: Database, day: string): Promise<number> {
  const row = await user.getFirstAsync<{ requests: number }>('SELECT requests FROM LabelRequestCount WHERE day = ?', [
    day,
  ]);
  return row?.requests ?? 0;
}

export async function reserveRequest(user: Database, day: string, limit: number): Promise<boolean> {
  const { changes } = await user.runAsync(
    `INSERT INTO LabelRequestCount (day, requests) VALUES (?, 1)
     ON CONFLICT (day) DO UPDATE SET requests = requests + 1 WHERE requests < ?`,
    [day, limit],
  );
  return changes > 0;
}

export function listSources(catalog: Database): Promise<SourceRow[]> {
  return catalog.getAllAsync<SourceRow>(
    'SELECT source_id AS id, title, authors, publisher, year, url, doi FROM Source ORDER BY source_id',
    [],
  );
}

export const sourceLink = (source: SourceRow) => (source.doi ? `https://doi.org/${source.doi}` : source.url);

export function citation(source: SourceRow): string {
  const head = source.authors || source.publisher;
  const parts = [source.year ? `${head} (${source.year})` : head, source.title];
  if (source.authors && source.publisher) parts.push(source.publisher);
  return `[${source.id}] ${parts.filter(Boolean).join('. ')}. ${sourceLink(source)}`;
}
