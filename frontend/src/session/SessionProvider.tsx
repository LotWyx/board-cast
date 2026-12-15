import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, type Session, type SessionTiming, type StartedSession, type User } from '../api';
import { syncClock } from '../hooks/useCountdown';
import { EMPTY_AUTH, loadAuth, saveAuth, type AuthState } from '../lib/authStorage';

interface SessionContextValue {
  user: User | null;
  session: Session | null;
  /** remember — «Запомнить меня»: хранить вход 30 дней, а не до закрытия браузера */
  signIn: (user: User, remember: boolean) => void;
  signOut: () => Promise<void>;
  /**
   * Бросает ApiError, если плату заняли, она не в сети или я уже на ней с другого устройства.
   * Если я был подключён к другой плате, тот сеанс сервер завершает (switchedFrom).
   */
  startSession: (boardId: string) => Promise<StartedSession>;
  /** `afterRelease` выполняется до сброса сеанса — например, обновить список плат без мигания */
  releaseSession: (afterRelease?: () => Promise<void>) => Promise<void>;
  /** Обновить профиль в состоянии (свежие данные с сервера) */
  setUser: (user: User) => void;
  /** Забыть сеанс без запроса к серверу: сервер его уже завершил (время, администратор, стенд пропал) */
  dropSession: () => void;
  /** Новые сроки сеанса с сервера (после прошивки или «Продлить сеанс») */
  setTiming: (timing: SessionTiming) => void;
  /** Попросить SessionWatcher сверить сеанс с сервером сейчас, не дожидаясь опроса */
  requestSync: () => void;
  /** Растёт на каждый requestSync */
  syncRequest: number;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(() => loadAuth());
  const [syncRequest, setSyncRequest] = useState(0);

  const update = useCallback((next: AuthState) => {
    saveAuth(next);
    setState(next);
  }, []);

  const setUser = useCallback((user: User) => {
    setState((prev) => {
      const next = { ...prev, user };
      saveAuth(next);
      return next;
    });
  }, []);

  // При открытии приложения сверяем профиль с сервером: роль и ФИО могли поменяться
  const loggedIn = state.user !== null;
  useEffect(() => {
    if (!loggedIn) return;
    let alive = true;
    api
      .currentUser()
      .then((user) => alive && setUser(user))
      .catch(() => {
        /* нет сети — работаем с сохранённым профилем; протухший токен обработает api */
      });
    return () => {
      alive = false;
    };
  }, [loggedIn, setUser]);

  const releaseSession = useCallback(async (afterRelease?: () => Promise<void>) => {
    if (state.session) await api.releaseSession(state.session.boardId);
    await afterRelease?.();
    update({ ...state, session: null });
  }, [state, update]);

  const value = useMemo<SessionContextValue>(
    () => ({
      user: state.user,
      session: state.session,
      signIn: (user, remember) => update({ user, session: null, remember }),
      signOut: async () => {
        if (state.session) await api.releaseSession(state.session.boardId);
        await api.logout().catch(() => {
          /* сервер недоступен — локально всё равно выходим */
        });
        update(EMPTY_AUTH);
      },
      startSession: async (boardId) => {
        const started = await api.startSession(boardId);
        syncClock();
        update({ ...state, session: started.session });
        return started;
      },
      releaseSession,
      setUser,
      dropSession: () => update({ ...state, session: null }),
      setTiming: (timing) =>
        setState((prev) => {
          if (!prev.session) return prev;
          const next = { ...prev, session: { ...prev.session, ...timing } };
          saveAuth(next);
          return next;
        }),
      requestSync: () => setSyncRequest((n) => n + 1),
      syncRequest,
    }),
    [state, update, releaseSession, setUser, syncRequest],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error('useSession вызван вне SessionProvider');
  return ctx;
}
