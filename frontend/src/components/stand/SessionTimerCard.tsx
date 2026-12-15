import { Button } from '../ui/Button';
import { useCountdown } from '../../hooks/useCountdown';
import { formatDuration } from '../../lib/format';
import { timerTextColor, timerTone, type TimerTone } from '../../lib/session';
import { cn } from '../../lib/cn';

interface SessionTimerCardProps {
  endsAt: number;
  /** Полная длительность сеанса, с */
  totalSeconds?: number;
  onRelease: () => void;
}

const cardBackground: Record<TimerTone, string> = {
  normal: 'bg-forest-gradient',
  warn: 'bg-[radial-gradient(120%_140%_at_100%_0%,#7a4a12_0%,#3a2612_40%,var(--color-night)_100%)]',
  critical: 'bg-[radial-gradient(120%_140%_at_100%_0%,#8a1f17_0%,#3d1512_40%,var(--color-night)_100%)]',
};

export function SessionTimerCard({ endsAt, totalSeconds, onRelease }: SessionTimerCardProps) {
  const seconds = useCountdown(endsAt);
  const tone = timerTone(seconds, totalSeconds);

  return (
    <section
      aria-label="Время сеанса"
      className={cn(
        'flex items-center justify-between gap-3 rounded-card p-5 text-white shadow-dark sm:p-6 lg:flex-col lg:items-stretch lg:p-7',
        cardBackground[tone],
      )}
    >
      <div>
        {/* подпись «Осталось» не показываем — её слышат только экранные дикторы */}
        <span className="sr-only">Осталось</span>
        <p
          role="timer"
          aria-live="off"
          className={cn(
            'font-mono text-[32px] font-medium leading-none tracking-[-0.02em] tabular-nums sm:text-5xl lg:text-[56px]',
            timerTextColor[tone],
          )}
        >
          {formatDuration(seconds)}
        </p>
      </div>
      <Button variant="onDark" size="md" onClick={onRelease} className="shrink-0 max-sm:px-5 lg:w-full">
        <span className="lg:hidden">Освободить</span>
        <span className="max-lg:hidden">Освободить плату</span>
      </Button>
    </section>
  );
}
