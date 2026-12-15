import { useId } from 'react';
import { ChevronDown } from 'lucide-react';

/** Оформление поля ввода, как у TextField: для select, textarea, datetime-local */
const fieldClass =
  'w-full rounded-2xl border border-ink/25 bg-white px-4 text-base text-ink outline-none transition-all duration-200 hover:border-ink/50 focus:border-ink focus:shadow-[inset_0_0_0_1px_var(--color-ink)]';

export function SelectField({
  label,
  value,
  onChange,
  options,
  hint,
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [string, string][];
  hint?: string;
  className?: string;
}) {
  const id = useId();
  return (
    <div className={`flex flex-col gap-2 ${className ?? ''}`}>
      <label htmlFor={id} className="text-[15px] font-semibold leading-5">
        {label}
      </label>
      <div className="relative">
        <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={`${fieldClass} h-14 cursor-pointer appearance-none pr-10`}>
          {options.map(([v, text]) => (
            <option key={v} value={v}>
              {text}
            </option>
          ))}
        </select>
        <ChevronDown className="pointer-events-none absolute right-3.5 top-1/2 size-5 -translate-y-1/2 text-muted" aria-hidden />
      </div>
      {hint && <p className="text-sm leading-5 text-muted">{hint}</p>}
    </div>
  );
}
