import { ApiError } from './errors';

export type Gemini = { key: string; baseUrl?: string; retryDelaysMs?: number[] };
type Part = { text: string } | { inlineData: { data: string; mimeType: string } };
export type FunctionCall = { id?: string; name: string; args?: Record<string, unknown> };
type ContentPart = {
  text?: string;
  thought?: boolean;
  functionCall?: FunctionCall;
  functionResponse?: { id?: string; name: string; response: object };
};
export type Content = { role?: string; parts?: ContentPart[] };
export type Question = { instruction: string; parts: Part[]; schema: object; timeoutMs: number };
type Answer = { candidates?: { content?: Content }[] };

export const UNCLEAR_ANSWER = 'Yapay zekâdan anlaşılır bir cevap gelmedi. Tekrar deneyebilirsin.';
export const REJECTED_KEY = 'Google bu Gemini anahtarını kabul etmedi. Anahtarı kontrol edip yeniden gir.';
const UNREACHABLE = 'Yapay zekâya şu an ulaşılamadı. İnternetini kontrol edip biraz sonra tekrar dene.';
const BASE_URL = 'https://generativelanguage.googleapis.com';
const MODELS = ['gemini-3.5-flash-lite', 'gemini-3.6-flash'];
const RETRY_STATUSES = [429, 500, 503, 504];
const SWITCH_STATUSES = [429, 504];
const RETRY_DELAYS_MS = [1000, 3000];
const CHAT_TIMEOUT_MS = 20000;
const CHAT_DEADLINE_MS = 35000;
const CHECK_TIMEOUT_MS = 15000;

type Reply = { status: number; text: string };

async function send(gemini: Gemini, path: string, timeoutMs: number, body?: object): Promise<Reply | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(`${gemini.baseUrl ?? BASE_URL}/v1beta/models/${path}`, {
      method: body ? 'POST' : 'GET',
      headers: { 'Content-Type': 'application/json', 'x-goog-api-key': gemini.key },
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    return { status: response.status, text: await response.text() };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

const isRejected = ({ status, text }: Reply) =>
  status === 401 || status === 403 || (status === 400 && text.includes('API_KEY_INVALID'));

export const contentText = ({ parts }: Content) =>
  (parts ?? [])
    .filter((part) => !part.thought)
    .map((part) => part.text ?? '')
    .join('');

function answerContent(body: string): Content | null {
  try {
    return (JSON.parse(body) as Answer).candidates?.[0]?.content ?? {};
  } catch {
    return null;
  }
}

export async function askGemini(
  gemini: Gemini,
  { instruction, parts, schema, timeoutMs }: Question,
  reserve: () => Promise<boolean>,
): Promise<{ text: string; model: string }> {
  const body = {
    contents: [{ role: 'user', parts }],
    systemInstruction: { role: 'user', parts: [{ text: instruction }] },
    generationConfig: {
      responseMimeType: 'application/json',
      responseJsonSchema: schema,
      thinkingConfig: { thinkingLevel: 'LOW' },
    },
  };
  for (const model of MODELS) {
    if (!(await reserve())) throw new ApiError('Bugünkü yapay zekâ hakkın doldu.', 429);
    const reply = await send(gemini, `${model}:generateContent`, timeoutMs, body);
    if (reply?.status === 200) return { text: contentText(answerContent(reply.text) ?? {}), model };
    console.warn(`Gemini ${model} cevap vermedi: ${reply?.status ?? 'bağlantı yok'}`);
    if (reply && isRejected(reply)) throw new ApiError(REJECTED_KEY, 503);
    if (reply && !RETRY_STATUSES.includes(reply.status)) break;
  }
  throw new ApiError(UNREACHABLE, 503);
}

export class GeminiFailure extends Error {
  readonly reason: string | null;
  readonly isRejected: boolean;

  constructor(reply: Reply | null) {
    super('Gemini cevap vermedi');
    this.isRejected = reply !== null && isRejected(reply);
    this.reason = reply && reply.status !== 200 ? `${reply.status} ${errorStatus(reply.text)}`.trim() : null;
  }
}

function errorStatus(body: string): string {
  try {
    return (JSON.parse(body) as { error?: { status?: string } }).error?.status ?? '';
  } catch {
    return '';
  }
}

export function startConversation(
  gemini: Gemini,
  instruction: string,
  functions: object[],
): (contents: Content[]) => Promise<Content> {
  const deadline = Date.now() + CHAT_DEADLINE_MS;
  const delays = [...(gemini.retryDelaysMs ?? RETRY_DELAYS_MS), null];
  let models = MODELS;
  return async (contents) => {
    const body = {
      contents,
      systemInstruction: { role: 'user', parts: [{ text: instruction }] },
      tools: [{ functionDeclarations: functions }],
      generationConfig: { thinkingConfig: { thinkingLevel: 'LOW' } },
    };
    let reply: Reply | null = null;
    for (const model of models) {
      for (const delay of delays) {
        if (Date.now() >= deadline) throw new GeminiFailure(reply);
        reply = await send(gemini, `${model}:generateContent`, CHAT_TIMEOUT_MS, body);
        if (reply?.status === 200) {
          const content = answerContent(reply.text);
          if (content) return content;
          throw new GeminiFailure(reply);
        }
        console.warn(`Gemini ${model} cevap vermedi: ${reply?.status ?? 'bağlantı yok'}`);
        if (reply && !RETRY_STATUSES.includes(reply.status)) throw new GeminiFailure(reply);
        if (!reply || SWITCH_STATUSES.includes(reply.status) || delay === null) break;
        await new Promise((resolve) => setTimeout(resolve, delay));
      }
      if (models.length > 1) models = models.filter((m) => m !== model);
    }
    throw new GeminiFailure(reply);
  };
}

export async function checkGeminiKey(gemini: Gemini): Promise<void> {
  const reply = await send(gemini, MODELS[0], CHECK_TIMEOUT_MS);
  if (!reply || reply.status >= 500 || reply.status === 429)
    throw new ApiError('Anahtar şu an denetlenemedi. İnternetini kontrol edip tekrar dene.', 503);
  if (isRejected(reply)) throw new ApiError(REJECTED_KEY, 422);
}
