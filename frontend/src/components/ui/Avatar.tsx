import { cn } from '../../lib/cn';

interface AvatarProps {
  initials: string;
  size?: 'md' | 'lg';
  className?: string;
}

export function Avatar({ initials, size = 'md', className }: AvatarProps) {
  return (
    <span
      aria-hidden
      className={cn(
        'inline-flex shrink-0 items-center justify-center rounded-full bg-[linear-gradient(135deg,var(--color-brand-light),#1fa43a)] text-[15px] font-bold text-ink',
        size === 'md' ? 'size-11' : 'size-12',
        className,
      )}
    >
      {initials}
    </span>
  );
}
