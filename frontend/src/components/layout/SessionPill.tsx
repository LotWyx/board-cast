import { ArrowRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useCountdown } from '../../hooks/useCountdown';
import { formatDuration } from '../../lib/format';
import { timerTone, type TimerTone } from '../../lib/session';
import { cn } from '../../lib/cn';

interface SessionPillProps {
  boardId: string;
  boardName: string;
  endsAt: number;
  /** Текущая страница — страница этого стенда */
  active?: boolean;
  /** Компактный вид для мобайла — только таймер */
  compact?: boolean;
  onClick?: () => void;
}

const timeColor: Record<TimerTone, string> = {
  normal: 'text-brand-light',
  warn: 'text-busy-dot',
  critical: 'text-live animate-pulse',
};

const dotColor: Record<TimerTone, string> = {
  normal: 'bg-brand shadow-[0_0_0_3px_rgb(40_190_70/0.25)]',
  warn: 'bg-busy-dot',
  critical: 'bg-live',
};

export function SessionPill({ boardId, boardName, endsAt, active = false, compact = false, onClick }: SessionPillProps) {
  const seconds = useCountdown(endsAt);
  const tone = timerTone(seconds);
  const time = formatDuration(seconds);

  return (
    <Link
      to={`/boards/${boardId}`}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      aria-label={`Сеанс: ${boardName}, осталось ${time}`}
      className={cn(
        'focus-ring group inline-flex min-h-11 items-center gap-2.5 rounded-full bg-[radial-gradient(120%_160%_at_0%_0%,#245c33_0%,var(--color-forest)_35%,var(--color-night)_100%)] text-white',
        'shadow-[0_10px_24px_-10px_rgb(14_18_14/0.7)] transition-all duration-200 hover:brightness-125 active:scale-[0.98]',
        active && 'ring-2 ring-brand ring-offset-2 ring-offset-white',
        compact ? 'py-2 pl-3.5 pr-4' : 'py-1.5 pl-4 pr-1.5',
      )}
    >
      <span aria-hidden className={cn('size-2.5 rounded-full', dotColor[tone])} />
      {!compact && <span className="text-[15px] font-semibold">{boardName}</span>}
      <span className={cn('font-mono text-[15px] font-medium tabular-nums', timeColor[tone])}>{time}</span>
      {!compact && (
        <span className="inline-flex size-9 items-center justify-center rounded-full bg-white/10 transition-all duration-200 group-hover:translate-x-0.5 group-hover:bg-white/20">
          <ArrowRight className="size-[18px]" />
        </span>
      )}
    </Link>
  );
}
