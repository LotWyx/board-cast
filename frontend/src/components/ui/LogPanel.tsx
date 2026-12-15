import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowDown, Check, Copy, Download } from 'lucide-react';
import type { LogLine, LogTone } from '../../api';
import { cn } from '../../lib/cn';
import { IconButton } from './Button';

export type LogState = 'idle' | 'running' | 'success' | 'error';

interface LogPanelProps {
  title?: string;
  lines: LogLine[];
  state: LogState;
  /** Имя файла для «Скачать», без расширения */
  downloadName?: string;
  className?: string;
}

const toneClass: Record<LogTone, string> = {
  muted: 'text-white/55',
  default: 'text-white/90',
  success: 'text-brand-light',
  error: 'text-[#ff6b5e]',
};

const indicator: Record<LogState, string> = {
  idle: 'border-[1.5px] border-white/70',
  running: 'bg-white animate-pulse',
  success: 'bg-brand',
  error: 'bg-live',
};

/** Насколько близко к низу (px) считаем, что пользователь «следит» за логом */
const STICK_THRESHOLD = 24;

export function LogPanel({ title = 'quartus_pgm', lines, state, downloadName = 'quartus_pgm', className }: LogPanelProps) {
  const bodyRef = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState(false);
  // null — пользователь у низа лога, автопрокрутка включена;
  // число — сколько строк было, когда он пролистал вверх (остальные считаем непрочитанными).
  // Родитель сбрасывает состояние через key при новом запуске прошивки.
  const [seenAt, setSeenAt] = useState<number | null>(null);
  const unseen = seenAt === null ? 0 : Math.max(0, lines.length - seenAt);

  useLayoutEffect(
    () => {
      const el = bodyRef.current;
      if (el && seenAt === null) el.scrollTop = el.scrollHeight;
    },
    // lines.length намеренно: прокручиваем к низу при каждой новой строке
    // oxlint-disable-next-line react/exhaustive-effect-dependencies
    [lines.length, seenAt],
  );

  useEffect(() => {
    if (!copied) return;
    const id = window.setTimeout(() => setCopied(false), 1500);
    return () => window.clearTimeout(id);
  }, [copied]);

  const onScroll = () => {
    const el = bodyRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < STICK_THRESHOLD;
    if (atBottom) setSeenAt(null);
    else if (seenAt === null) setSeenAt(lines.length);
  };

  const jumpToEnd = () => {
    const el = bodyRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    setSeenAt(null);
  };

  const text = () => lines.map((l) => l.text).join('\n');

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text());
      setCopied(true);
    } catch {
      /* буфер обмена недоступен */
    }
  };

  const download = () => {
    const blob = new Blob([text() + '\n'], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');
    a.href = url;
    a.download = `${downloadName}_${stamp}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const empty = lines.length === 0;

  return (
    <div className={cn('relative flex flex-col overflow-hidden rounded-panel bg-[linear-gradient(180deg,#1e1f1e_0%,#121312_100%)]', className)}>
      <div className="flex items-center justify-between gap-3 border-b border-white/10 py-1.5 pl-5 pr-1.5">
        <div className="flex items-center gap-2.5 font-mono text-sm text-white/90">
          <span aria-hidden className={cn('size-2 rounded-full', indicator[state])} />
          {title}
        </div>
        <div className="flex">
          <IconButton label="Скачать журнал (.txt)" tone="ghostDark" onClick={download} disabled={empty}>
            <Download className="size-[18px]" />
          </IconButton>
          <IconButton label={copied ? 'Скопировано' : 'Скопировать журнал'} tone="ghostDark" onClick={copy} disabled={empty}>
            {copied ? <Check className="size-[18px] text-brand-light" /> : <Copy className="size-[18px]" />}
          </IconButton>
        </div>
      </div>

      <div
        ref={bodyRef}
        onScroll={onScroll}
        role="log"
        aria-live="polite"
        // прокручиваемая область должна быть доступна с клавиатуры (стрелки, PgUp/PgDn)
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
        aria-label="Вывод программатора"
        className="focus-ring max-h-[320px] min-h-[180px] overflow-y-auto px-5 py-4 font-mono text-[13px] font-medium leading-6 [overflow-wrap:anywhere] sm:min-h-[220px]"
      >
        {empty ? (
          <p className="text-white/55">$ ожидание запуска прошивки…</p>
        ) : (
          lines.map((line, i) => (
            <p key={i} data-line={i} className={cn('rounded transition-colors duration-700', toneClass[line.tone])}>
              {line.text}
            </p>
          ))
        )}
        {state === 'running' && (
          <span aria-hidden className="inline-block animate-pulse text-white/80">
            ▌
          </span>
        )}
      </div>

      {unseen > 0 && (
        <button
          type="button"
          onClick={jumpToEnd}
          className="focus-ring absolute bottom-3 left-1/2 inline-flex min-h-9 -translate-x-1/2 cursor-pointer items-center gap-1.5 rounded-full bg-white px-3.5 text-sm font-semibold text-ink shadow-pop transition-all duration-200 hover:bg-surface"
        >
          <ArrowDown className="size-4" />
          Новые строки: {unseen}
        </button>
      )}
    </div>
  );
}
