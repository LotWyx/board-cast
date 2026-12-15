import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Bell, BellRing, Clock, Loader2 } from 'lucide-react';
import { api, type Board, type BoardStatus } from '../../api';
import { StatusBadge } from '../ui/StatusBadge';
import { BoardIllustration } from '../ui/BoardIllustration';
import { Card } from '../ui/Card';
import { useToast } from '../ui/Toast';
import { cn } from '../../lib/cn';

interface BoardCardProps {
  board: Board;
  /** На этой плате идёт мой сеанс */
  mine: boolean;
  /** У меня сеанс на другой плате — подключение сюда завершит тот сеанс */
  switching: boolean;
  starting: boolean;
  onStart: (board: Board) => void;
}

/**
 * «Медиа»-зона, три легко различимых вида:
 * свободна — зелёное свечение; занята — нейтральный тёмный; недоступна — светло-серая, «выключенная».
 */
const mediaBg: Record<BoardStatus | 'mine', string> = {
  free: 'bg-[radial-gradient(90%_70%_at_50%_115%,#2a8a40_0%,var(--color-forest)_45%,var(--color-night)_100%)]',
  mine: 'bg-[radial-gradient(90%_70%_at_50%_115%,#2a8a40_0%,var(--color-forest)_45%,var(--color-night)_100%)]',
  busy: 'bg-[radial-gradient(90%_80%_at_50%_120%,#3b3e3b_0%,#1c1f1c_55%,var(--color-night)_100%)]',
  offline: 'bg-surface-strong',
  disabled: 'bg-surface-strong',
};

const ctaBase =
  'focus-ring group/btn flex min-h-12 w-full items-center justify-between gap-2 rounded-full py-1.5 pl-5 pr-1.5 text-base font-semibold transition-all duration-200 active:scale-[0.98] sm:min-h-14 sm:pl-6 sm:text-[17px]';

/** Круг со стрелкой внутри кнопки: на телефоне меньше, чтобы карточка была компактной */
const ctaIcon =
  'inline-flex size-9 shrink-0 items-center justify-center rounded-full transition-transform duration-200 group-hover/btn:translate-x-0.5 sm:size-11';

export function BoardCard({ board, mine, switching, starting, onStart }: BoardCardProps) {
  const visual = mine ? 'mine' : board.status;
  // недоступные платы — серым
  const grey = !mine && (board.status === 'offline' || board.status === 'disabled');
  const dark = !grey;

  // Телефон: горизонтальная карточка (миниатюра слева, ~110 px высотой) — 20 плат не растягиваются на 8 000 px.
  // С sm: вертикальная, как в макете, но с более низкой медиа-зоной.
  return (
    <Card
      as="article"
      padding="none"
      className={cn(
        'group flex gap-3 p-2 transition-all duration-200 max-sm:items-center sm:flex-col sm:gap-0',
        grey
          ? 'bg-white/60 shadow-none'
          : 'hover:-translate-y-0.5 hover:shadow-[0_20px_40px_-16px_rgb(20_20_20/0.24)]',
      )}
    >
      <div
        className={cn(
          'relative flex shrink-0 items-center justify-center overflow-hidden max-sm:size-[88px] max-sm:rounded-[18px] sm:aspect-[16/7] sm:rounded-[22px]',
          mediaBg[visual],
        )}
      >
        {board.snapshotUrl ? (
          <img src={board.snapshotUrl} alt={`Последний кадр с камеры: ${board.name}`} className="absolute inset-0 size-full object-cover" />
        ) : (
          <BoardIllustration
            active={visual === 'free' || visual === 'mine'}
            tone={dark ? 'dark' : 'light'}
            className="w-[78%] max-w-[180px] transition-transform duration-200 group-hover:scale-[1.03] sm:mt-4 sm:w-[34%]"
          />
        )}
        <StatusBadge kind={visual} className="absolute left-3 top-3 max-sm:hidden" />
      </div>

      <div className="flex min-w-0 flex-1 flex-col gap-2 pr-1 sm:gap-4 sm:px-4 sm:pb-4 sm:pt-4">
        {/* модель ПЛИС у всех стендов одна — она указана в подзаголовке списка и на странице стенда */}
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <h2 className={cn('text-xl font-bold leading-7 tracking-[-0.02em] sm:text-[26px] sm:leading-8', grey && 'text-muted')}>
            {board.name}
          </h2>
          <StatusBadge
            kind={visual}
            // на белой карточке белый значок теряется — даём ему серую подложку
            className={cn('px-2.5 py-1 text-[13px] sm:hidden', (grey || visual === 'busy') && 'bg-surface')}
          />
        </div>

        <CardAction board={board} mine={mine} switching={switching} starting={starting} onStart={onStart} />
      </div>
    </Card>
  );
}

function CardAction({ board, mine, switching, starting, onStart }: BoardCardProps) {
  if (mine) {
    return (
      <Link to={`/boards/${board.id}`} className={cn(ctaBase, 'bg-ink text-white hover:bg-ink-hover')}>
        Продолжить работу
        <span className={cn(ctaIcon, 'bg-brand text-ink')}>
          <ArrowRight className="size-5" />
        </span>
      </Link>
    );
  }

  if (board.status === 'free') {
    return (
      <button
          type="button"
          onClick={() => onStart(board)}
          disabled={starting}
          className={cn(
            ctaBase,
            'cursor-pointer bg-brand-gradient text-ink shadow-brand hover:brightness-105 hover:shadow-brand-hover active:brightness-95',
            'disabled:pointer-events-none disabled:bg-surface disabled:bg-none disabled:text-muted disabled:shadow-none',
          )}
        >
          <span className="truncate">{starting ? 'Подключаемся…' : switching ? 'Перейти сюда' : 'Начать работу'}</span>
          <span className={cn(ctaIcon, 'bg-ink text-white')}>
            {starting ? <Loader2 className="size-5 animate-spin" /> : <ArrowRight className="size-5" />}
          </span>
        </button>
    );
  }

  if (board.status === 'busy' && board.mine) {
    return (
      <div aria-disabled className="flex min-h-12 items-center justify-center rounded-full bg-surface px-5 text-center text-[15px] text-muted sm:min-h-14">
        Вы работаете с ней с другого устройства
      </div>
    );
  }

  if (board.status === 'busy') return <BusyAction board={board} />;

  return (
    <div aria-disabled className="flex min-h-12 items-center justify-center rounded-full border border-dashed border-ink/15 px-5 text-base text-muted sm:min-h-14">
      {board.status === 'disabled' ? 'Отключена администратором' : 'Нет связи со стендом'}
    </div>
  );
}

/** Занятая плата: время освобождения + подписка на уведомление */
function BusyAction({ board }: { board: Board }) {
  const toast = useToast();
  const [state, setState] = useState<'idle' | 'pending' | 'subscribed'>('idle');

  const subscribe = async () => {
    setState('pending');
    try {
      await api.notifyWhenFree(board.id);
      setState('subscribed');
      toast({ tone: 'success', title: `Сообщим, когда ${board.name.toLowerCase()} освободится` });
    } catch {
      setState('idle');
      toast({ tone: 'error', title: 'Не удалось подписаться, попробуйте ещё раз' });
    }
  };

  return (
    <div className="flex min-h-12 items-center justify-between gap-2 rounded-full bg-surface py-0.5 pl-4 pr-0.5 text-ink sm:min-h-14 sm:py-1.5 sm:pl-5 sm:pr-1.5">
      <span className="flex min-w-0 items-center gap-2 text-[15px]">
        <Clock className="size-[18px] shrink-0 text-busy-dot" aria-hidden />
        <span className="truncate">
          Освободится в <span className="font-mono font-medium">{board.freeAt ?? '—'}</span>
        </span>
      </span>
      <button
        type="button"
        onClick={subscribe}
        disabled={state !== 'idle'}
        aria-pressed={state === 'subscribed'}
        aria-label={state === 'subscribed' ? 'Сообщим, когда освободится' : 'Уведомить, когда освободится'}
        title={state === 'subscribed' ? 'Сообщим, когда освободится' : 'Уведомить, когда освободится'}
        className={cn(
          'focus-ring inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full transition-all duration-200 active:scale-95',
          state === 'subscribed'
            ? 'cursor-default bg-brand-soft text-brand-text'
            : 'bg-white text-ink shadow-[0_2px_8px_rgb(20_20_20/0.08)] hover:bg-white/70',
        )}
      >
        {state === 'pending' ? (
          <Loader2 className="size-[18px] animate-spin" />
        ) : state === 'subscribed' ? (
          <BellRing className="size-[18px]" />
        ) : (
          <Bell className="size-[18px]" />
        )}
      </button>
    </div>
  );
}
