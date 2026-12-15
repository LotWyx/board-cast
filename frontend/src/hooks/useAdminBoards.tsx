import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, type AdminBoard } from '../api';

const POLL_MS = 5000;

interface AdminBoardsValue {
  /** Подробности по стендам для администратора: ключ — id в интерфейсе («01») */
  byUiId: Map<string, AdminBoard>;
  list: AdminBoard[];
  loaded: boolean;
  error: boolean;
  reload: () => Promise<void>;
  /** Подставить свежие данные стенда после действия (без ожидания опроса) */
  replace: (board: AdminBoard) => void;
}

const AdminBoardsContext = createContext<AdminBoardsValue | null>(null);

/**
 * Данные администратора на странице «Стенды»: кто работает, прошивка, проверки связи.
 * Опрашивает сервер, пока открыта страница. Для студента не используется вовсе.
 */
export function AdminBoardsProvider({ children }: { children: ReactNode }) {
  const [list, setList] = useState<AdminBoard[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState(false);

  const reload = useCallback(async () => {
    try {
      setList(await api.admin.boards());
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoaded(true);
    }
  }, []);

  useEffect(() => {
    void reload();
    const id = window.setInterval(() => void reload(), POLL_MS);
    return () => window.clearInterval(id);
  }, [reload]);

  const value = useMemo<AdminBoardsValue>(
    () => ({
      byUiId: new Map(list.map((b) => [b.uiId, b])),
      list,
      loaded,
      error,
      reload,
      replace: (next) => setList((all) => all.map((b) => (b.id === next.id ? next : b))),
    }),
    [list, loaded, error, reload],
  );

  return <AdminBoardsContext.Provider value={value}>{children}</AdminBoardsContext.Provider>;
}

/** null — страница открыта не администратором (провайдера нет) */
export function useAdminBoards(): AdminBoardsValue | null {
  return useContext(AdminBoardsContext);
}
