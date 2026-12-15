import type { ReactNode } from 'react';
import { cn } from '../../lib/cn';

interface CodeTagProps {
  children: ReactNode;
  tone?: 'gray' | 'white';
  className?: string;
}

/** Моноширинная «пилюля»: модель ПЛИС, ограничения файла и т. п. */
export function CodeTag({ children, tone = 'gray', className }: CodeTagProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center whitespace-nowrap rounded-full px-3 py-1.5 font-mono text-[13px] font-medium leading-none',
        tone === 'gray' ? 'bg-surface text-muted' : 'bg-white text-ink shadow-[0_2px_8px_rgb(20_20_20/0.06)]',
        className,
      )}
    >
      {children}
    </span>
  );
}
