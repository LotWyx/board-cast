/** HTTP-клиент бэкенда: токен входа, запросы, ошибки. Общий для http.ts и adminHttp.ts. */
import { AUTH_KEY } from '../lib/authStorage';

export const BASE = (import.meta.env.VITE_API_URL ?? '/api').replace(/\/$/, '');
const TOKEN_KEY = 'boardcast.token';

// ---------- Токен входа ----------

export function readToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY) ?? localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function writeToken(token: string | null, remember = false) {
  try {
    sessionStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(TOKEN_KEY);
    if (token) (remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, token);
  } catch {
    /* хранилище недоступно (приватный режим) */
  }
}

/** Токен истёк или отозван: забываем вход и уходим на страницу входа */
function forceSignOut() {
  writeToken(null);
  try {
    sessionStorage.removeItem(AUTH_KEY);
    localStorage.removeItem(AUTH_KEY);
  } catch {
    /* ignore */
  }
  if (window.location.pathname !== '/login') window.location.assign('/login');
}

// ---------- HTTP ----------

export class HttpError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly body: unknown,
  ) {
    super(message);
  }
}

function detailOf(body: unknown, fallback: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const { detail } = body as { detail: unknown };
    if (typeof detail === 'string') return detail;
    // ошибка валидации FastAPI: [{msg, loc}, ...]
    if (Array.isArray(detail) && typeof detail[0]?.msg === 'string') return detail[0].msg;
  }
  return fallback;
}

export interface RequestOptions {
  method?: string;
  json?: unknown;
  form?: FormData;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  /** Без токена (вход, сводка плат) */
  anonymous?: boolean;
  /** Тело ответа не разбирать — вернуть Response (файлы, картинки) */
  raw?: boolean;
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<{ data: T; response: Response }> {
  const headers: Record<string, string> = { ...opts.headers };
  const token = opts.anonymous ? null : readToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.json);
  } else if (opts.form) {
    body = opts.form;
  }

  const response = await fetch(`${BASE}${path}`, { method: opts.method ?? 'GET', headers, body, signal: opts.signal });
  if (response.ok && opts.raw) return { data: undefined as T, response };
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    // 401 с WWW-Authenticate — это сам вход (токен). 401 без него у /board/* — сессия платы.
    if (response.status === 401 && !opts.anonymous && response.headers.has('WWW-Authenticate')) forceSignOut();
    throw new HttpError(response.status, detailOf(data, `Ошибка сервера (${response.status})`), data);
  }
  return { data: data as T, response };
}

/** Адрес WebSocket того же API: /api → ws(s)://хост/api */
export function wsUrl(path: string): string {
  const base = /^https?:/.test(BASE) ? BASE.replace(/^http/, 'ws') : `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${BASE}`;
  return `${base}${path}`;
}
