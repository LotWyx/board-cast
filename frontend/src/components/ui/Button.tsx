import type { ComponentPropsWithRef, ReactNode } from 'react';
import { cn } from '../../lib/cn';

/**
 * primary — главное действие (зелёная); outline — второстепенное; danger — подтверждение
 * необратимого действия; dangerOutline — необратимое действие в ряду обычных кнопок;
 * onDark — на тёмном фоне; dark и muted — только для особых случаев.
 */
export type ButtonVariant = 'primary' | 'outline' | 'danger' | 'dangerOutline' | 'dark' | 'onDark' | 'muted';
export type ButtonSize = 'sm' | 'md' | 'lg';

const variants: Record<ButtonVariant, string> = {
  primary: 'bg-brand-gradient text-ink shadow-brand hover:brightness-105 hover:shadow-brand-hover active:brightness-95',
  outline: 'border border-ink/25 bg-white text-ink hover:border-ink hover:bg-surface/50 active:bg-surface',
  danger: 'bg-danger text-white hover:bg-[#9e1f15] active:bg-[#8a1b12]',
  dangerOutline: 'border border-danger/35 bg-white text-danger hover:border-danger hover:bg-danger-soft/60 active:bg-danger-soft',
  dark: 'bg-ink text-white hover:bg-ink-hover active:bg-black',
  onDark: 'border border-white/20 bg-white/[0.06] text-white hover:border-white/40 hover:bg-white/[0.12] active:bg-white/[0.18]',
  muted: 'bg-surface-strong text-ink hover:bg-[#e2e4e2] active:bg-[#d9dbd9]',
};

const sizes: Record<ButtonSize, string> = {
  sm: 'min-h-11 px-5 text-[15px]',
  md: 'min-h-12 px-6 text-base',
  lg: 'min-h-14 px-7 text-[17px]',
};

export interface ButtonProps extends ComponentPropsWithRef<'button'> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  fullWidth?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

export function Button({
  variant = 'primary',
  size = 'md',
  fullWidth = false,
  leftIcon,
  rightIcon,
  className,
  children,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        'focus-ring inline-flex cursor-pointer items-center justify-center gap-2.5 rounded-full font-semibold leading-none transition-all duration-200 active:scale-[0.98]',
        variants[variant],
        sizes[size],
        fullWidth && 'w-full',
        'disabled:pointer-events-none disabled:border-transparent disabled:bg-surface-strong disabled:bg-none disabled:text-muted/80 disabled:shadow-none',
        className,
      )}
      {...rest}
    >
      {leftIcon}
      {children}
      {rightIcon}
    </button>
  );
}

export type IconButtonTone = 'light' | 'white' | 'dark' | 'glass' | 'ghostDark';

const iconTones: Record<IconButtonTone, string> = {
  light: 'bg-surface text-ink hover:bg-[#e6e8e6] active:bg-[#dcdedc]',
  white: 'bg-white text-ink shadow-[0_2px_8px_rgb(20_20_20/0.08)] hover:bg-surface/60 active:bg-surface',
  dark: 'bg-ink text-white hover:bg-ink-hover active:bg-black',
  glass: 'border border-white/15 bg-black/40 text-white backdrop-blur hover:bg-black/60 active:bg-black/70',
  ghostDark: 'bg-transparent text-white/80 hover:bg-white/10 hover:text-white active:bg-white/15',
};

interface IconButtonProps extends ComponentPropsWithRef<'button'> {
  label: string;
  tone?: IconButtonTone;
  children: ReactNode;
}

export function IconButton({ label, tone = 'light', className, children, type = 'button', ...rest }: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={cn(
        'focus-ring inline-flex size-11 shrink-0 cursor-pointer items-center justify-center rounded-full transition-all duration-200 active:scale-95',
        'disabled:pointer-events-none disabled:opacity-40',
        iconTones[tone],
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
}
