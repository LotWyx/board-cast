import { cn } from '../../lib/cn';

export type BadgeKind =
  | 'free'
  | 'busy'
  | 'offline'
  | 'disabled'
  | 'mine'
  | 'live'
  | 'flashing'
  | 'done'
  | 'error'
  | 'session'
  | 'noSignal';

interface BadgeConfig {
  label: string;
  className: string;
  dot?: 'solid' | 'ring';
  dotClassName?: string;
}

const glowBrand = 'bg-brand shadow-[0_0_0_3px_rgb(40_190_70/0.2)]';

const BADGES: Record<BadgeKind, BadgeConfig> = {
  free: {
    label: 'Свободна',
    className: 'bg-white text-brand-text shadow-[0_6px_16px_-6px_rgb(40_190_70/0.6)]',
    dot: 'solid',
    dotClassName: glowBrand,
  },
  busy: { label: 'Занята', className: 'bg-white text-busy', dot: 'solid', dotClassName: 'bg-busy-dot' },
  offline: { label: 'Не в сети', className: 'bg-white text-muted', dot: 'ring', dotClassName: 'border-muted' },
  disabled: { label: 'Отключена', className: 'bg-white text-muted', dot: 'ring', dotClassName: 'border-muted' },
  mine: {
    label: 'Ваш сеанс',
    className: 'bg-ink text-white',
    dot: 'solid',
    dotClassName: `${glowBrand} animate-pulse`,
  },
  live: {
    label: 'В эфире',
    className: 'border border-white/10 bg-ink/80 text-white backdrop-blur',
    dot: 'solid',
    dotClassName: 'bg-live shadow-[0_0_0_3px_rgb(240_68_56/0.25)] animate-pulse',
  },
  flashing: { label: 'Прошивка…', className: 'bg-ink text-white' },
  done: { label: 'Плата прошита', className: 'bg-brand-soft text-brand-text' },
  error: { label: 'Ошибка', className: 'bg-danger-soft text-danger' },
  session: { label: 'Сеанс активен', className: 'bg-brand-soft text-brand-text', dot: 'solid', dotClassName: glowBrand },
  noSignal: {
    label: 'Нет сигнала',
    className: 'border border-white/15 bg-ink/80 text-white/90',
    dot: 'ring',
    dotClassName: 'border-white/80',
  },
};

interface StatusBadgeProps {
  kind: BadgeKind;
  /** Переопределить подпись по умолчанию */
  label?: string;
  className?: string;
}

export function StatusBadge({ kind, label, className }: StatusBadgeProps) {
  const cfg = BADGES[kind];
  return (
    <span
      className={cn(
        'inline-flex items-center gap-2 whitespace-nowrap rounded-full px-3 py-1.5 text-sm font-semibold leading-none',
        cfg.className,
        className,
      )}
    >
      {cfg.dot && (
        <span
          aria-hidden
          className={cn('size-2 rounded-full', cfg.dot === 'ring' && 'border-[1.5px]', cfg.dotClassName)}
        />
      )}
      {label ?? cfg.label}
    </span>
  );
}
