import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { api, ApiError, type Session } from '../api';
import { useCountdown } from '../hooks/useCountdown';
import { useBoards } from '../hooks/useBoards';
import { useToast } from '../components/ui/Toast';
import { Modal } from '../components/ui/Modal';
import { Button } from '../components/ui/Button';
import { timerTone } from '../lib/session';
import { formatLeft } from '../lib/format';
import { formatDuration } from '../lib/format';
import { useSession } from './SessionProvider';

/** Как часто сверять сеанс с сервером, мс */
const SYNC_MS = 15_000;
/** Расхождение сроков, которое не стоит пересохранять, мс */
const TIMING_TOLERANCE_MS = 1500;

const keyOf = (s: Session | null) => (s ? `${s.boardId}:${s.sessionId ?? ''}` : null);

/**
 * Следит за сеансом с платой:
 * - сверяет его с сервером (раз в 15 с, при возврате на вкладку, после прошивки);
 *   если сервер его завершил (время вышло, неактивность, администратор, подключение к другой
 *   плате с другого устройства), забывает сеанс и объясняет причину;
 * - предупреждает за 10 и 2 минуты до конца 90-минутного сеанса;
 * - после 30 минут без прошивок спрашивает «Хотите продлить сеанс?» и ждёт 5 минут.
 * Рисует только окно неактивности.
 */
export function SessionWatcher() {
  const { session, dropSession, releaseSession, setTiming, syncRequest } = useSession();
  const { reload } = useBoards();
  const toast = useToast();
  const navigate = useNavigate();

  // ответ сервера мог прийти уже после смены сеанса — тогда он ни о чём
  const current = useRef(session);
  useEffect(() => {
    current.current = session;
  });

  const ended = useCallback(
    (title: string, description?: string) => {
      dropSession();
      navigate('/boards');
      void reload();
      toast({ tone: 'warn', title, description: description ?? 'Плата освобождена.' });
    },
    [dropSession, navigate, reload, toast],
  );

  const sync = useCallback(async () => {
    const asked = current.current;
    if (!asked) return;
    try {
      const timing = await api.sessionTiming();
      if (keyOf(current.current) !== keyOf(asked)) return;
      if (timing.boardId !== asked.boardId) {
        ended(`Сеанс со стендом ${asked.boardId} завершён`, 'С другого устройства выполнено подключение к другой плате.');
        return;
      }
      const differs = (a: number | null, b: number | null) =>
        a === null || b === null ? a !== b : Math.abs(a - b) > TIMING_TOLERANCE_MS;
      if (
        differs(timing.endsAt, asked.endsAt) ||
        differs(timing.expiresAt, asked.expiresAt) ||
        differs(timing.idleWarningAt, asked.idleWarningAt)
      ) {
        setTiming({
          endsAt: timing.endsAt,
          expiresAt: timing.expiresAt,
          idleWarningAt: timing.idleWarningAt,
          totalSeconds: timing.totalSeconds,
        });
      }
    } catch (e) {
      if (keyOf(current.current) !== keyOf(asked)) return;
      if (e instanceof ApiError && e.code === 'not_found') ended(e.message);
      /* иначе сеть моргнула — сверимся в следующий раз */
    }
  }, [ended, setTiming]);

  // Опрос, возврат на вкладку
  const sessionKey = keyOf(session);
  useEffect(() => {
    if (!sessionKey) return;
    const tick = () => {
      if (document.visibilityState === 'visible') void sync();
    };
    const id = window.setInterval(tick, SYNC_MS);
    document.addEventListener('visibilitychange', tick);
    return () => {
      window.clearInterval(id);
      document.removeEventListener('visibilitychange', tick);
    };
  }, [sessionKey, sync]);

  // Просьба сверить сейчас (после прошивки)
  useEffect(() => {
    if (syncRequest > 0) void sync();
  }, [syncRequest, sync]);

  // Конец сеанса: сервер завершает его сам, спрашиваем — он и назовёт причину
  const left = useCountdown(session?.expiresAt ?? null);
  const over = session !== null && left <= 0;
  useEffect(() => {
    if (!over) return;
    const first = window.setTimeout(() => void sync(), 1000);
    const retry = window.setInterval(() => void sync(), 5000);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(retry);
    };
  }, [over, sync]);

  // Предупреждения о конце сеанса — вместе со сменой цвета таймера (оранжевый, красный)
  const toEnd = useCountdown(session?.endsAt ?? null);
  const warned = useRef<{ endsAt: number | null; warn: boolean; critical: boolean }>({
    endsAt: null,
    warn: false,
    critical: false,
  });
  useEffect(() => {
    if (!session) return;
    const w = warned.current;
    if (w.endsAt === null || Math.abs(w.endsAt - session.endsAt) > TIMING_TOLERANCE_MS) {
      // новый сеанс; если открыт уже в «жёлтой зоне» (например, после F5) — не дублируем старые предупреждения
      const tone = timerTone(Math.round((session.endsAt - Date.now()) / 1000), session.totalSeconds);
      warned.current = { endsAt: session.endsAt, warn: tone !== 'normal', critical: tone === 'critical' };
      return;
    }
    if (toEnd <= 0) return;
    const tone = timerTone(toEnd, session.totalSeconds);
    if (tone === 'critical' && !w.critical) {
      w.critical = w.warn = true;
      toast({
        tone: 'error',
        title: `Осталось ${formatLeft(toEnd)}`,
        description: 'Сохраните журнал прошивки: по окончании сеанса плата будет освобождена.',
      });
    } else if (tone === 'warn' && !w.warn) {
      w.warn = true;
      toast({ tone: 'warn', title: `До окончания сеанса ${formatLeft(toEnd)}` });
    }
  }, [toEnd, session, toast]);

  // Окно неактивности
  const toIdle = useCountdown(session?.idleWarningAt ?? null);
  const idle = session !== null && session.idleWarningAt !== null && toIdle <= 0 && !over;
  // как только пора спрашивать, сверяемся: прошивка могла уже отодвинуть срок
  useEffect(() => {
    if (idle) void sync();
  }, [idle, sync]);

  const extend = async () => {
    if (!session) return;
    try {
      setTiming(await api.extendSession(session.boardId));
      toast({ tone: 'success', title: 'Сеанс продлён' });
    } catch (e) {
      if (e instanceof ApiError && e.code === 'not_found') void sync();
      else toast({ tone: 'error', title: 'Не удалось продлить сеанс. Повторите попытку.' });
    }
  };

  const leave = async () => {
    try {
      await releaseSession(reload);
      navigate('/boards');
      toast({ tone: 'success', title: 'Сеанс завершён', description: 'Плата освобождена.' });
    } catch {
      toast({ tone: 'error', title: 'Не удалось освободить плату. Повторите попытку.' });
    }
  };

  return <IdleDialog open={idle} secondsLeft={left} onExtend={extend} onLeave={leave} />;
}

interface IdleDialogProps {
  open: boolean;
  secondsLeft: number;
  onExtend: () => Promise<void>;
  onLeave: () => Promise<void>;
}

/** «Вы были долго неактивны…» — окно не закрывается мимо кнопок: нужен явный ответ */
function IdleDialog({ open, secondsLeft, onExtend, onLeave }: IdleDialogProps) {
  const titleId = useId();
  const [busy, setBusy] = useState<'extend' | 'leave' | null>(null);
  const run = (kind: 'extend' | 'leave', action: () => Promise<void>) => async () => {
    setBusy(kind);
    try {
      await action();
    } finally {
      setBusy(null);
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => {}}
      closeOnBackdrop={false}
      labelledBy={titleId}
      role="alertdialog"
      className="w-[calc(100%-24px)] max-w-[480px] max-sm:mt-auto max-sm:mb-3"
    >
      <div className="rounded-card bg-white p-6 sm:p-7">
        <h2 id={titleId} className="text-[22px] font-bold leading-7 tracking-[-0.01em] sm:text-2xl">
          Продлить сеанс?
        </h2>
        <p className="mt-2 text-base text-muted">
          Вы давно ничего не прошивали. Если ещё работаете, продлите сеанс — иначе он завершится и плата освободится.
        </p>
        <p className="mt-4 text-base">
          Завершится через <span className="font-mono font-semibold tabular-nums">{formatDuration(secondsLeft).slice(3)}</span>
        </p>
        <div className="mt-6 grid grid-cols-2 gap-3">
          <Button variant="outline" onClick={run('leave', onLeave)} disabled={busy !== null}>
            {busy === 'leave' ? <Loader2 className="size-[18px] animate-spin" /> : 'Завершить'}
          </Button>
          {/* autofocus внутри <dialog> — рекомендованный спецификацией способ задать начальный фокус */}
          {/* oxlint-disable-next-line jsx-a11y/no-autofocus */}
          <Button onClick={run('extend', onExtend)} disabled={busy !== null} autoFocus>
            {busy === 'extend' ? <Loader2 className="size-[18px] animate-spin" /> : 'Продлить'}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
