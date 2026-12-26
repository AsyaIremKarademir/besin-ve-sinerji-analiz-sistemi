import { CHAT_FUNCTIONS, CHAT_PROMPT } from './chat-prompt';
import type { DayMeal } from './chat-session';
import { analysisPayload, buildParse, listOf, resolveItems, searchFoods, ToolError } from './chat-tools';
import type { Databases } from './database';
import { adviceAfter } from './day';
import { dayText } from './day-text';
import type { FoodIndex } from './food-index';
import { type Content, contentText, type FunctionCall, type Gemini, GeminiFailure, startConversation } from './gemini';
import { type Analysis, analyzeMeal } from './meal-analysis';
import { applyChange, type MealAction } from './meal-change';
import { buildResponse, responseText, sectionText } from './meal-response';
import type { StoredProfile } from './profile-store';

export type Turn = {
  databases: Databases;
  profile: StoredProfile;
  index: FoodIndex;
  text: string;
  meals: DayMeal[];
};
export type ChatResult = {
  text: string | null;
  note: string | null;
  analysis: Analysis | null;
  replaced: DayMeal | null;
  history: Content[] | null;
};
type Progress = Pick<ChatResult, 'analysis' | 'replaced'>;

const MAX_STEPS = 6;
const EMPTY_REPLY = 'Bunu tam anlayamadım. Ne yediğini biraz daha açık yazabilir misin?';
const STEP_LIMIT_REPLY = 'Bu mesajı işlerken çok fazla adım gerekti. Öğünü biraz daha sade yazıp tekrar dener misin?';
const PARTIAL_NOTE = '_Sohbet asistanı açıklamayı zamanında yazamadı; hesaplanan sonuçları doğrudan gösteriyorum._';
const EMPTY_MEAL =
  'Bu değişiklikle öğünde hiç gıda kalmıyor; öğün değiştirilmedi. Kullanıcıya öğünü Geçmiş sayfasından ' +
  'silebileceğini söyle.';

async function shareableReport(turn: Turn, { parse, meal, comparison, pairs, checks }: Analysis): Promise<string> {
  const response = await buildResponse(
    turn.databases.catalog,
    parse,
    meal,
    comparison,
    pairs.filter((pair) => !pair.profileFields.length),
    { warnings: checks.warnings.filter((w) => w.kind === 'upper_limit'), favors: [] },
  );
  return responseText(response);
}

async function dayReport({ databases, profile, meals }: Turn, { analysis, replaced }: Progress): Promise<string> {
  return dayText(await adviceAfter(databases, profile, meals, analysis, analysis && replaced), false);
}

async function analyzeCall(turn: Turn, args: Record<string, unknown>, progress: Progress): Promise<object> {
  const { index, databases, profile, meals, text } = turn;
  const { resolved, unresolved } = resolveItems(index, listOf(args.kalemler));
  const unknown = [...listOf(args.bilinmeyenler), ...unresolved.map((u) => u.yazilan)];
  const change = applyChange(
    index,
    meals,
    buildParse(index, text, args.ogun_zamani, resolved, unknown),
    (args.islem || 'yeni_ogun') as MealAction,
    listOf(args.cikarilanlar).map(String),
  );
  if (change.replaced && !change.parse.items.length) throw new ToolError(EMPTY_MEAL);
  progress.analysis = await analyzeMeal(databases.catalog, change.parse, profile);
  progress.replaced = change.replaced;
  return {
    ...analysisPayload(progress.analysis, await shareableReport(turn, progress.analysis), unresolved),
    ...(change.replaced ? { guncellenen_ogun: true } : {}),
    gunluk_durum: await dayReport(turn, progress),
  };
}

async function runCall(turn: Turn, { name, args = {} }: FunctionCall, progress: Progress): Promise<object> {
  try {
    if (name === 'gida_ara') {
      const found = searchFoods(turn.index, String(args.sorgu ?? ''));
      return found.length ? { sonuclar: found } : { sonuclar: [], bilgi: 'Veri tabanında eşleşen gıda yok.' };
    }
    if (name === 'ogun_analiz_et') return await analyzeCall(turn, args, progress);
    if (name === 'gunluk_durum') return { gunluk_durum: await dayReport(turn, progress) };
  } catch (e) {
    if (e instanceof ToolError) return { hata: e.message };
    throw e;
  }
  return { hata: `Bilinmeyen araç: ${name}` };
}

function withAlerts(text: string, analysis: Analysis | null): string {
  const alerts = analysis?.meal.foods.length ? undefined : analysis?.response.sections.find((s) => s.key === 'alerts');
  return alerts ? `${text}\n\n${sectionText(alerts)}` : text;
}

export async function chatAbout(turn: Turn, gemini: Gemini, history: Content[]): Promise<ChatResult> {
  const ask = startConversation(gemini, CHAT_PROMPT, CHAT_FUNCTIONS);
  const contents: Content[] = [...history, { role: 'user', parts: [{ text: turn.text }] }];
  const progress: Progress = { analysis: null, replaced: null };
  const finish = (text: string): ChatResult => ({
    ...progress,
    text: withAlerts(text, progress.analysis),
    note: null,
    history: contents,
  });
  for (let step = 0; step < MAX_STEPS; step++) {
    let content: Content;
    try {
      content = await ask(contents);
    } catch (e) {
      if (!(e instanceof GeminiFailure) || !progress.analysis) throw e;
      return { ...progress, text: null, note: PARTIAL_NOTE, history: null };
    }
    if (content.parts?.length) contents.push(content);
    const calls = (content.parts ?? []).flatMap((part) => part.functionCall ?? []);
    if (!calls.length) {
      const { analysis } = progress;
      return finish(contentText(content).trim() || (analysis ? responseText(analysis.response) : EMPTY_REPLY));
    }
    const parts: Content['parts'] = [];
    for (const call of calls)
      parts.push({
        functionResponse: { id: call.id, name: call.name, response: await runCall(turn, call, progress) },
      });
    contents.push({ role: 'user', parts });
  }
  return finish(STEP_LIMIT_REPLY);
}
