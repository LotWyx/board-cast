import { createContext, useCallback, useContext, useEffect, useReducer, useRef, useState, type ReactNode } from 'react';
import { api, type FirmwareRef } from '../api';
import { flashReducer, initialFlashState, type FlashState } from '../lib/flashReducer';
import { useSession } from './SessionProvider';

interface FlashContextValue extends FlashState {
  recent: FirmwareRef[];
  upload: (file: File) => Promise<boolean>;
  select: (firmware: FirmwareRef) => void;
  clear: () => void;
  flash: () => void;
}

const FlashContext = createContext<FlashContextValue | null>(null);

/**
 * Прошивка платы текущего сеанса: файл, поток лога, результат.
 *
 * Живёт на уровне приложения, а не страницы стенда: если студент ушёл к списку плат
 * и вернулся, прошивка продолжается, лог и результат на месте.
 * При смене платы (освобождение, выход, новый сеанс) идущая прошивка отменяется,
 * а состояние сбрасывается.
 */
export function FlashProvider({ boardId, children }: { boardId: string | null; children: ReactNode }) {
  const [state, dispatch] = useReducer(flashReducer, initialFlashState);
  const [recent, setRecent] = useState<FirmwareRef[]>([]);
  const cancelRef = useRef<(() => void) | null>(null);
  const { requestSync } = useSession();

  useEffect(() => {
    void api.recentFirmware().then(setRecent).catch(() => {});
  }, []);

  useEffect(
    () => () => {
      cancelRef.current?.();
      cancelRef.current = null;
      dispatch({ type: 'reset' });
    },
    // boardId намеренно: очистка срабатывает именно при смене платы и при размонтировании
    // oxlint-disable-next-line react/exhaustive-effect-dependencies
    [boardId],
  );

  const upload = useCallback(async (file: File) => {
    dispatch({ type: 'upload' });
    try {
      const firmware = await api.uploadFirmware(file);
      dispatch({ type: 'select', firmware });
      setRecent(await api.recentFirmware());
      return true;
    } catch {
      dispatch({ type: 'uploadFailed' });
      return false;
    }
  }, []);

  const select = useCallback((firmware: FirmwareRef) => dispatch({ type: 'select', firmware }), []);
  const clear = useCallback(() => dispatch({ type: 'clear' }), []);

  const flash = useCallback(() => {
    if (!boardId || !state.firmware) return;
    cancelRef.current?.();
    dispatch({ type: 'start' });
    cancelRef.current = api.flash(boardId, state.firmware.id, {
      onLine: (line, progress) => dispatch({ type: 'line', line, progress }),
      onDone: (result) => {
        cancelRef.current = null;
        dispatch({ type: 'done', result });
        // прошивка — активность: сервер отодвинул окно «Вы были долго неактивны», берём новые сроки
        requestSync();
      },
    });
  }, [boardId, state.firmware, requestSync]);

  return (
    <FlashContext.Provider value={{ ...state, recent, upload, select, clear, flash }}>
      {children}
    </FlashContext.Provider>
  );
}

export function useFlash(): FlashContextValue {
  const ctx = useContext(FlashContext);
  if (!ctx) throw new Error('useFlash вызван вне FlashProvider');
  return ctx;
}
