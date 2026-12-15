import { Button } from '../ui/Button';
import { useCountdown } from '../../hooks/useCountdown';
import { formatDuration } from '../../lib/format';
import { timerTone, type TimerTone } from '../../lib/session';
import { cn } from '../../lib/cn';

interface SessionTimerCardProps {
  endsAt: number;
  onRelease: () => void;
}

const toneStyle: Record<TimerTone, { card: string; time: string; hint?: string }> = {
  normal: { card: 'bg-forest-gradient', time: 'text-white' },
  warn: {
    card: 'bg-[radial-gradient(120%_140%_at_100%_0%,#7a4a12_0%,#3a2612_40%,var(--color-night)_100%)]',
    time: 'text-[#ffb35c]',
    hint: 'Меньше 10 минут',
  },
  critical: {
    card: 'bg-[radial-gradient(120%_140%_at_100%_0%,#8a1f17_0%,#3d1512_40%,var(--color-night)_100%)]',
    time: 'text-[#ff7a6e] animate-pulse',
    hint: 'Сеанс скоро завершится',
  },
};

export function SessionTimerCard({ endsAt, onRelease }: SessionTimerCardProps) {
  const seconds = useCountdown(endsAt);
  const tone = timerTone(seconds);
  const style = toneStyle[tone];

  return (
    <section
      aria-label="Время сеанса"
      className={cn(
        'flex items-center justify-between gap-3 rounded-card p-5 text-white shadow-dark sm:p-6 lg:flex-col lg:items-stretch lg:p-7',
        style.card,
      )}
    >
      <div>
        <p className="text-[15px] text-white/70">
          Осталось
          {style.hint && <span className="font-semibold text-white max-sm:hidden"> · {style.hint}</span>}
        </p>
        <p
          role="timer"
          aria-live="off"
          className={cn(
            'mt-1 font-mono text-[32px] font-medium leading-none tracking-[-0.02em] tabular-nums sm:text-5xl lg:text-[56px]',
            style.time,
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
