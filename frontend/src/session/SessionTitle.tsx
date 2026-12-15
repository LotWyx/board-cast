import { useEffect } from 'react';
import { useCountdown } from '../hooks/useCountdown';
import { formatDuration } from '../lib/format';
import { timerTone } from '../lib/session';

const BASE_TITLE = 'BoardCast — удалённая лаборатория ПЛИС';

/**
 * Пока идёт сеанс, показывает оставшееся время в заголовке вкладки:
 * студент видит его, даже переключившись в Quartus. Меньше 10 минут — со значком ⚠.
 * Ничего не рисует; отдельный компонент, чтобы ежесекундный тик не перерисовывал страницу.
 */
export function SessionTitle({ endsAt, boardName }: { endsAt: number | null; boardName: string | null }) {
  const seconds = useCountdown(endsAt);

  useEffect(() => {
    if (endsAt === null || !boardName || seconds <= 0) {
      document.title = BASE_TITLE;
      return;
    }
    const mark = timerTone(seconds) === 'normal' ? '' : '⚠ ';
    document.title = `${mark}${formatDuration(seconds)} · ${boardName} — BoardCast`;
  }, [endsAt, boardName, seconds]);

  // при выходе из приложения (размонтирование) возвращаем обычный заголовок
  useEffect(
    () => () => {
      document.title = BASE_TITLE;
    },
    [],
  );

  return null;
}
