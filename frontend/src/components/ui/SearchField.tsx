import { Search } from 'lucide-react';
import { cn } from '../../lib/cn';

export function SearchField({
  value,
  onChange,
  placeholder = 'ФИО или логин',
  label = 'Поиск по ФИО, логину или группе',
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  label?: string;
  className?: string;
}) {
  return (
    <div className={cn('relative lg:w-[280px]', className)}>
      <Search className="pointer-events-none absolute left-4 top-1/2 size-5 -translate-y-1/2 text-muted" aria-hidden />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={label}
        className="h-14 w-full rounded-2xl border border-ink/25 bg-white pl-12 pr-4 text-base text-ink outline-none transition-all duration-200 placeholder:text-muted/60 hover:border-ink/50 focus:border-ink focus:shadow-[inset_0_0_0_1px_var(--color-ink)]"
      />
    </div>
  );
}
