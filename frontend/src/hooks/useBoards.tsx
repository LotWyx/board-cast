import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, type Board } from '../api';

interface BoardsContextValue {
  boards: Board[];
  loading: boolean;
  error: string | null;
  /** Когда был отправлен запрос, давший текущий список (мс) */
  fetchedAt: number;
  reload: () => Promise<void>;
}

/** Как часто тихо обновлять статусы плат, мс. С бэкендом заменится подпиской по WebSocket. */
const REFRESH_MS = 20_000;

const BoardsContext = createContext<BoardsContextValue | null>(null);

/** Общий список стендов: навбар, список и страница стенда видят одни и те же данные */
export function BoardsProvider({ children }: { children: ReactNode }) {
  const [boards, setBoards] = useState<Board[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [fetchedAt, setFetchedAt] = useState(0);

  const reload = useCallback(async () => {
    const started = Date.now();
    try {
      setBoards(await api.getBoards());
      setFetchedAt(started);
      setError(null);
    } catch {
      setError('Не удалось загрузить список стендов');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let alive = true;
    const started = Date.now();
    api
      .getBoards()
      .then((list) => alive && (setBoards(list), setFetchedAt(started), setError(null)))
      .catch(() => alive && setError('Не удалось загрузить список стендов'))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, []);

  // Тихое автообновление: по таймеру, пока вкладка видна, и сразу при возврате на вкладку.
  // Без скелетонов — карточки просто меняют статус.
  useEffect(() => {
    const tick = () => {
      if (document.visibilityState === 'visible') void reload();
    };
    const id = window.setInterval(tick, REFRESH_MS);
    document.addEventListener('visibilitychange', tick);
    return () => {
      window.clearInterval(id);
      document.removeEventListener('visibilitychange', tick);
    };
  }, [reload]);

  return <BoardsContext.Provider value={{ boards, loading, error, fetchedAt, reload }}>{children}</BoardsContext.Provider>;
}

export function useBoards(): BoardsContextValue {
  const ctx = useContext(BoardsContext);
  if (!ctx) throw new Error('useBoards вызван вне BoardsProvider');
  return ctx;
}
