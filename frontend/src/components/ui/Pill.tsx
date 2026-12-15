import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';

export type PillTone = 'brand' | 'busy' | 'danger' | 'ink' | 'muted';

const tones: Record<PillTone, string> = {
  brand: 'bg-brand-soft text-brand-text',
  busy: 'bg-busy-soft text-busy',
  danger: 'bg-danger-soft text-danger',
  ink: 'bg-ink text-white',
  muted: 'bg-surface-strong text-muted',
};

export function Pill({ tone, children, className }: { tone: PillTone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-1 text-[13px] font-semibold leading-none',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
