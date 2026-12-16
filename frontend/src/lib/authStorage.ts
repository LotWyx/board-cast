import type { Session, User } from '../api/types';

/**
 * Где фронтенд хранит вход между перезагрузками.
 *
 * «Запомнить меня» выключено → sessionStorage: вход живёт до закрытия вкладки/браузера.
 * «Запомнить меня» включено → localStorage на REMEMBER_DAYS дней.
 *
 * Срок самого входа задаёт сервер по флагу `remember` (SESSION_REMEMBER_DAYS, по умолчанию
 * те же 30 дней; без галочки — 12 часов). Истёк токен раньше — сервер ответит 401, и сайт
 * отправит на страницу входа.
 */

export const AUTH_KEY = 'boardcast.auth';
export const REMEMBER_DAYS = 30;
const DAY_MS = 24 * 60 * 60 * 1000;

export interface AuthState {
  user: User | null;
  session: Session | null;
  remember: boolean;
}

interface Persisted extends AuthState {
  /** Когда запомненный вход истекает (только для localStorage) */
  expiresAt?: number;
}

export interface Storages {
  session: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
  local: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
}

export const EMPTY_AUTH: AuthState = { user: null, session: null, remember: false };

function browserStorages(): Storages {
  return { session: window.sessionStorage, local: window.localStorage };
}

function read(store: Storages['session']): Persisted | null {
  try {
    const raw = store.getItem(AUTH_KEY);
    return raw ? (JSON.parse(raw) as Persisted) : null;
  } catch {
    return null;
  }
}

export function loadAuth(now = Date.now(), storages: Storages = browserStorages()): AuthState {
  try {
    // вход «до закрытия браузера» важнее запомненного: так работает свежий вход без галочки
    let data = read(storages.session);
    if (!data) {
      data = read(storages.local);
      if (data && (!data.expiresAt || data.expiresAt <= now)) {
        storages.local.removeItem(AUTH_KEY);
        data = null;
      }
    }
    if (!data?.user) return EMPTY_AUTH;
    // сеанс с платой, истёкший пока страница была закрыта, не восстанавливаем
    // (сохранённое старой версией сайта, без expiresAt, тоже)
    const session = data.session && data.session.expiresAt > now ? data.session : null;
    return { user: data.user, session, remember: Boolean(data.remember) };
  } catch {
    return EMPTY_AUTH;
  }
}

export function saveAuth(state: AuthState, now = Date.now(), storages: Storages = browserStorages()): void {
  try {
    storages.session.removeItem(AUTH_KEY);
    storages.local.removeItem(AUTH_KEY);
    if (!state.user) return;
    if (state.remember) {
      const data: Persisted = { ...state, expiresAt: now + REMEMBER_DAYS * DAY_MS };
      storages.local.setItem(AUTH_KEY, JSON.stringify(data));
    } else {
      storages.session.setItem(AUTH_KEY, JSON.stringify(state));
    }
  } catch {
    /* хранилище недоступно (приватный режим) — работаем без сохранения */
  }
}
