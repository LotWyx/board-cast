import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Bell, BellRing, Loader2 } from 'lucide-react';
import { api, type Board, type BoardStatus } from '../../api';
import { StatusBadge } from '../ui/StatusBadge';
import { ChipIllustration } from '../ui/ChipIllustration';
import { BoardAdminPanel } from './BoardAdminPanel';
import { useSession } from '../../session/SessionProvider';
import { Card } from '../ui/Card';
import { useToast } from '../ui/Toast';
import { cn } from '../../lib/cn';

/** Серая строка состояния внизу карточки: занята, нет связи, отключена */
// шрифт как у кнопки «Начать работу»: полужирный, 16/17 px
const statusRow =
  'flex min-h-12 items-center rounded-full bg-surface px-5 text-base font-semibold text-muted sm:min-h-14 sm:pl-6 sm:text-[17px]';

interface BoardCardProps {
  board: Board;
  /** На этой плате идёт мой сеанс */
  mine: boolean;
  /** У меня сеанс на другой плате — подключение сюда завершит тот сеанс */
  switching: boolean;
  starting: boolean;
  onStart: (board: Board) => void;
  /** Показать семейство ПЛИС — когда в лаборатории платы разных типов */
  showFamily?: boolean;
}

/**
 * «Медиа»-зона в стиле плашки сеанса в шапке: тёмный фон, из левого верхнего угла — градиент цвета
 * состояния (зелёный / оранжевый / серый), за процессором — мягкое свечение. Классы целиком — иначе Tailwind их не увидит.
 */
const mediaBg: Record<'free' | 'busy' | 'off', string> = {
  free: 'bg-[image:radial-gradient(30%_44%_at_50%_58%,rgb(61_212_102/0.2)_0%,transparent_100%),radial-gradient(120%_160%_at_0%_0%,#245c33_0%,#173521_35%,#0e120e_100%)]',
  busy: 'bg-[image:radial-gradient(30%_44%_at_50%_58%,rgb(240_144_46/0.2)_0%,transparent_100%),radial-gradient(120%_160%_at_0%_0%,#6e4312_0%,#36240f_35%,#0e120e_100%)]',
  off: 'bg-[image:radial-gradient(120%_160%_at_0%_0%,#3a3e3a_0%,#222522_35%,#0e120e_100%)]',
};

const chipOf: Record<BoardStatus | 'mine', 'free' | 'busy' | 'off'> = {
  free: 'free',
  mine: 'free',
  busy: 'busy',
  offline: 'off',
  disabled: 'off',
};

const ctaBase =
  'focus-ring group/btn flex min-h-12 w-full items-center justify-between gap-2 rounded-full py-1.5 pl-5 pr-1.5 text-base font-semibold transition-all duration-200 active:scale-[0.98] sm:min-h-14 sm:pl-6 sm:text-[17px]';

/** Круг со стрелкой внутри кнопки: на телефоне меньше, чтобы карточка была компактной */
const ctaIcon =
  'inline-flex size-9 shrink-0 items-center justify-center rounded-full transition-transform duration-200 group-hover/btn:translate-x-0.5 sm:size-11';

export function BoardCard({ board, mine, switching, starting, onStart, showFamily = false }: BoardCardProps) {
  const visual = mine ? 'mine' : board.status;
  const isAdmin = useSession().user?.role === 'admin';
  // открытое меню должно быть поверх соседних карточек
  const [menuOpen, setMenuOpen] = useState(false);

  // Телефон: горизонтальная карточка (миниатюра слева, ~110 px высотой) — 20 плат не растягиваются на 8 000 px.
  // С sm: вертикальная, как в макете, но с более низкой медиа-зоной.
  return (
    <Card
      as="article"
      data-tour={visual === 'free' ? 'card' : undefined}
      padding="none"
      className={cn(
        'group relative flex gap-3 p-2 transition-all duration-300 max-sm:items-center sm:flex-col sm:gap-0',
        menuOpen && 'z-30',
        'hover:-translate-y-0.5 hover:shadow-[0_20px_40px_-16px_rgb(20_20_20/0.24)]',
      )}
    >
      <div
        className={cn(
          'relative flex shrink-0 items-center justify-center overflow-hidden max-sm:size-[88px] max-sm:rounded-[18px] sm:aspect-[16/9] sm:rounded-[22px]',
          mediaBg[chipOf[visual]],
        )}
      >
        {board.snapshotUrl ? (
          <img
            src={board.snapshotUrl}
            alt={`Последний кадр с камеры: ${board.name}`}
            className="absolute inset-0 size-full object-cover"
          />
        ) : (
          <ChipIllustration
            state={chipOf[visual]}
            className={cn(
              'h-[72%] transition-transform duration-200 group-hover:scale-[1.03] sm:mt-7 sm:h-[60%]',
              chipOf[visual] === 'off' && 'opacity-70',
            )}
          />
        )}
        <StatusBadge kind={visual} className="absolute left-3 top-3 max-sm:hidden" />
      </div>

      <div className="flex min-w-0 flex-1 flex-col gap-2 pr-1 sm:gap-4 sm:px-4 sm:pb-4 sm:pt-4">
        {/* семейство ПЛИС — только если платы в лаборатории разные; чип целиком — на странице стенда */}
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <h2 className="text-xl font-bold leading-7 tracking-[-0.02em] sm:text-[26px] sm:leading-8">{board.name}</h2>
          {showFamily && board.family && (
            <span title={board.chip} className="text-[15px] font-medium text-muted sm:order-last sm:basis-full sm:-mt-1">
              {board.family}
            </span>
          )}
          <StatusBadge
            kind={visual}
            // на белой карточке белый значок теряется — даём ему серую подложку
            className="bg-surface px-2.5 py-1 text-[13px] sm:hidden"
          />
        </div>

        <CardAction board={board} mine={mine} switching={switching} starting={starting} onStart={onStart} />
      </div>
      {isAdmin && <BoardAdminPanel board={board} onOpenChange={setMenuOpen} />}
    </Card>
  );
}

function CardAction({ board, mine, switching, starting, onStart }: BoardCardProps) {
  if (mine) {
    return (
      <Link to={`/boards/${board.id}`} className={cn(ctaBase, 'bg-ink text-white hover:bg-ink-hover')}>
        Продолжить работу
        <span className={cn(ctaIcon, 'bg-[linear-gradient(135deg,#3dd466_0%,#28be46_55%,#1d9c38_100%)] text-ink')}>
          <ArrowRight className="size-5" />
        </span>
      </Link>
    );
  }

  // свой сеанс на этой плате недавно закончился — повторно занять её можно не сразу
  if (board.status === 'free' && board.cooldownUntil) {
    return (
      <div aria-disabled className={statusRow}>
        <span className="truncate">
          Доступен вам с <span className="tabular-nums">{board.cooldownUntil}</span>
        </span>
      </div>
    );
  }

  if (board.status === 'free') {
    return (
      <button
        type="button"
        data-tour="start"
        onClick={() => onStart(board)}
        disabled={starting}
        className={cn(
          ctaBase,
          'cursor-pointer bg-[linear-gradient(100deg,#3dd466_0%,#28be46_55%,#1d9c38_100%)] text-ink hover:brightness-105 active:brightness-95',
          'disabled:pointer-events-none disabled:bg-surface disabled:bg-none disabled:text-muted disabled:shadow-none',
        )}
      >
        <span className="truncate">{starting ? 'Подключение…' : switching ? 'Перейти на стенд' : 'Начать работу'}</span>
        <span className={cn(ctaIcon, 'bg-ink text-white')}>
          {starting ? <Loader2 className="size-5 animate-spin" /> : <ArrowRight className="size-5" />}
        </span>
      </button>
    );
  }

  if (board.status === 'busy' && board.mine) {
    return (
      <div aria-disabled className={cn(statusRow, 'justify-center text-center')}>
        Сеанс открыт на другом устройстве
      </div>
    );
  }

  // занят, нет связи, отключён — серая строка с причиной и колокольчиком «сообщить, когда станет доступен»
  return (
    <NotifyRow board={board}>
      {board.status === 'busy' ? (
        <>
          Освободится в <span className="tabular-nums">{board.freeAt ?? '—'}</span>
        </>
      ) : board.status === 'disabled' ? (
        'Отключён администратором'
      ) : (
        'Нет связи со стендом'
      )}
    </NotifyRow>
  );
}

/** Недоступный стенд: причина + подписка на уведомление, когда стенд станет доступен */
function NotifyRow({ board, children }: { board: Board; children: ReactNode }) {
  const toast = useToast();
  const [state, setState] = useState<'idle' | 'pending' | 'subscribed'>('idle');

  const subscribe = async () => {
    setState('pending');
    try {
      await api.notifyWhenFree(board.id);
      setState('subscribed');
      toast({
        tone: 'success',
        title: 'Уведомление включено',
        description: `Вы получите уведомление, когда ${board.name.toLowerCase()} станет доступен.`,
      });
    } catch {
      setState('idle');
      toast({ tone: 'error', title: 'Не удалось оформить подписку. Повторите попытку.' });
    }
  };

  return (
    <div className="flex min-h-12 items-center justify-between gap-2 rounded-full bg-surface py-0.5 pl-5 pr-0.5 font-semibold text-muted sm:min-h-14 sm:py-1.5 sm:pl-6 sm:pr-1.5">
      <span className="flex min-w-0 items-center text-base sm:text-[17px]">
        <span className="truncate whitespace-nowrap tracking-[-0.01em]">{children}</span>
      </span>
      <button
        type="button"
        onClick={subscribe}
        disabled={state !== 'idle'}
        aria-pressed={state === 'subscribed'}
        data-tour="notify"
        aria-label={state === 'subscribed' ? 'Уведомление включено' : 'Уведомить, когда стенд станет доступен'}
        title={state === 'subscribed' ? 'Уведомление включено' : 'Уведомить, когда стенд станет доступен'}
        className={cn(
          'focus-ring inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full transition-all duration-200 active:scale-95',
          // подписка видна только по значку (колокольчик со звуковыми волнами), без смены цвета
          'bg-white text-ink shadow-[0_2px_8px_rgb(20_20_20/0.08)]',
          state === 'subscribed' ? 'cursor-default' : 'hover:bg-white/70',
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
