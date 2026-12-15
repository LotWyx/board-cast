import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react';
import { CircleAlert, CircleCheck, Clock, X } from 'lucide-react';
import { cn } from '../../lib/cn';

type ToastTone = 'info' | 'success' | 'warn' | 'error';

interface ToastItem {
  id: number;
  title: string;
  description?: string;
  tone: ToastTone;
}

type ShowToast = (toast: Omit<ToastItem, 'id' | 'tone'> & { tone?: ToastTone }) => void;

const ToastContext = createContext<ShowToast | null>(null);

const toneStyle: Record<ToastTone, { icon: ReactNode; className: string }> = {
  info: { icon: <CircleCheck className="size-5 text-brand-light" />, className: 'bg-ink text-white' },
  success: { icon: <CircleCheck className="size-5 text-brand-light" />, className: 'bg-ink text-white' },
  warn: { icon: <Clock className="size-5 text-busy-dot" />, className: 'bg-ink text-white' },
  error: { icon: <CircleAlert className="size-5 text-live" />, className: 'bg-ink text-white' },
};

const LIFETIME_MS = 6000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => setItems((list) => list.filter((t) => t.id !== id)), []);

  const show = useCallback<ShowToast>(
    ({ tone = 'info', ...rest }) => {
      const id = nextId.current++;
      setItems((list) => [...list.slice(-2), { id, tone, ...rest }]);
      window.setTimeout(() => dismiss(id), LIFETIME_MS);
    },
    [dismiss],
  );

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-0 z-[60] flex flex-col items-center gap-2 p-3 sm:bottom-4"
      >
        {items.map((t) => (
          <div
            key={t.id}
            role={t.tone === 'error' || t.tone === 'warn' ? 'alert' : 'status'}
            className={cn(
              'pointer-events-auto flex w-full max-w-[440px] items-start gap-3 rounded-panel py-3.5 pl-4 pr-2 shadow-pop transition-all duration-200 starting:translate-y-2 starting:opacity-0',
              toneStyle[t.tone].className,
            )}
          >
            <span className="mt-0.5 shrink-0">{toneStyle[t.tone].icon}</span>
            <div className="min-w-0 flex-1">
              <p className="text-[15px] font-semibold leading-5">{t.title}</p>
              {t.description && <p className="mt-1 text-sm leading-5 text-white/70">{t.description}</p>}
            </div>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              aria-label="Закрыть уведомление"
              className="focus-ring -my-1 inline-flex size-9 shrink-0 cursor-pointer items-center justify-center rounded-full text-white/60 transition-all duration-200 hover:bg-white/10 hover:text-white"
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ShowToast {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast вызван вне ToastProvider');
  return ctx;
}
