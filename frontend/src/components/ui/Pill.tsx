import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';

export type PillTone = 'brand' | 'busy' | 'danger' | 'muted';

const tones: Record<PillTone, { pill: string; dot: string }> = {
  brand: { pill: 'bg-brand-soft text-brand-text', dot: 'bg-brand' },
  busy: { pill: 'bg-busy-soft text-busy', dot: 'bg-busy-dot' },
  danger: { pill: 'bg-danger-soft text-danger', dot: 'bg-danger' },
  muted: { pill: 'bg-surface-strong text-muted', dot: 'bg-muted/60' },
};

/** Маленький бейдж статуса для таблиц и счётчиков — та же форма, что у StatusBadge */
export function Pill({ tone, children, className }: { tone: PillTone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-[13px] font-semibold leading-none',
        tones[tone].pill,
        className,
      )}
    >
      <span aria-hidden className={cn('size-1.5 shrink-0 rounded-full', tones[tone].dot)} />
      {children}
    </span>
  );
}
