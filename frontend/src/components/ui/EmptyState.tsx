import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';

type EmptyVariant = 'white' | 'dashed' | 'darkGreen' | 'dark';

interface EmptyStateProps {
  icon: ReactNode;
  /** Подложка иконки */
  iconTone?: 'amber' | 'gray' | 'glass' | 'none';
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  variant?: EmptyVariant;
  /** Слот в левом верхнем углу (например, статус-метка) */
  topLeft?: ReactNode;
  className?: string;
}

const variantClass: Record<EmptyVariant, string> = {
  white: 'bg-white shadow-card',
  dashed: 'border-2 border-dashed border-ink/15 bg-white/60',
  darkGreen: 'bg-forest-gradient text-white',
  dark: 'bg-[radial-gradient(120%_100%_at_50%_0%,#1e211e_0%,#0e100e_100%)] text-white',
};

const iconToneClass: Record<NonNullable<EmptyStateProps['iconTone']>, string> = {
  amber: 'size-16 rounded-full bg-[#fcebd5] text-busy',
  gray: 'size-16 rounded-full bg-surface-strong text-muted',
  glass: 'size-16 rounded-full bg-white/10 text-white',
  none: '',
};

export function EmptyState({
  icon,
  iconTone = 'gray',
  title,
  description,
  action,
  variant = 'white',
  topLeft,
  className,
}: EmptyStateProps) {
  const onDark = variant === 'darkGreen' || variant === 'dark';
  return (
    <div
      className={cn(
        'relative flex flex-col items-center justify-center rounded-card px-6 py-12 text-center sm:px-10 sm:py-16',
        variantClass[variant],
        className,
      )}
    >
      {topLeft && <div className="absolute left-4 top-4">{topLeft}</div>}

      <div className={cn('mb-5 inline-flex items-center justify-center', iconToneClass[iconTone])}>{icon}</div>

      <h2 className="text-[22px] font-bold leading-7 tracking-[-0.01em]">{title}</h2>

      {description && (
        <p className={cn('mt-3 text-base leading-6', onDark ? 'text-white/70' : 'text-muted')}>{description}</p>
      )}

      {action && <div className="mt-6 flex flex-wrap justify-center gap-3">{action}</div>}
    </div>
  );
}
