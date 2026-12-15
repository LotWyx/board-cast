import { Check, History, ScrollText, X, Zap } from 'lucide-react';
import { Button, IconButton } from '../ui/Button';
import { Card, CardHeader } from '../ui/Card';
import { FileDropzone } from './FileDropzone';
import { formatMb } from '../../lib/format';
import { cn } from '../../lib/cn';
import type { FlashStatus } from '../../lib/flashReducer';
import type { FirmwareRef } from '../../api';
import type { LogError } from '../../lib/log';

interface FirmwarePanelProps {
  status: FlashStatus;
  firmware: FirmwareRef | null;
  recent: FirmwareRef[];
  onUpload: (file: File) => Promise<boolean>;
  onSelect: (firmware: FirmwareRef) => void;
  onClear: () => void;
  onFlash: () => void;
  /** Первая ошибка из лога — показываем её вместо общего текста */
  error?: LogError | null;
  /** Прокрутить к логу (и к строке ошибки, если передан номер) */
  onShowLog: (lineIndex?: number) => void;
  /** Стенд не в сети — прошивка недоступна */
  disabled?: boolean;
}

export function FirmwarePanel({
  status,
  firmware,
  recent,
  onUpload,
  onSelect,
  onClear,
  onFlash,
  error,
  onShowLog,
  disabled = false,
}: FirmwarePanelProps) {
  const flashing = status === 'flashing';
  const finished = status === 'success' || status === 'error';

  return (
    <Card aria-labelledby="firmware-title" className="flex flex-col gap-4">
      <CardHeader title="Прошивка" titleId="firmware-title" />

      {status === 'success' && <ResultBanner tone="success" title="Прошивка выполнена" description={firmware?.name} mono />}
      {status === 'error' && (
        <ResultBanner
          tone="error"
          title="Ошибка прошивки"
          description={error?.message ?? 'Проверьте соответствие модели ПЛИС.'}
          code={error?.code}
          actionLabel="Перейти к ошибке в журнале"
          onAction={() => onShowLog(error?.index)}
        />
      )}

      {!finished &&
        (firmware ? (
          <FileRow firmware={firmware} onClear={onClear} locked={flashing} />
        ) : (
          <>
            <FileDropzone onFile={onUpload} uploading={status === 'uploading'} disabled={disabled} />
            {recent.length > 0 && <RecentList items={recent} onSelect={onSelect} disabled={disabled || status === 'uploading'} />}
          </>
        ))}

      {finished ? (
        <div className="flex flex-col gap-3">
          <Button size="lg" fullWidth onClick={onFlash} disabled={disabled}>
            {status === 'success' ? 'Прошить повторно' : 'Повторить прошивку'}
          </Button>
          <Button variant="outline" size="lg" fullWidth onClick={onClear} disabled={disabled}>
            Выбрать другой файл
          </Button>
        </div>
      ) : (
        <Button
          size="lg"
          fullWidth
          onClick={onFlash}
          disabled={!firmware || flashing || disabled}
          leftIcon={!flashing && firmware ? <Zap className="size-5" /> : undefined}
        >
          {flashing ? 'Выполняется прошивка…' : 'Прошить плату'}
        </Button>
      )}
    </Card>
  );
}

function SofTile({ small = false }: { small?: boolean }) {
  return (
    <span
      aria-hidden
      className={cn(
        'inline-flex shrink-0 items-center justify-center bg-[radial-gradient(100%_100%_at_0%_0%,#245c33,var(--color-night))] font-mono font-medium text-brand-light',
        small ? 'size-9 rounded-[10px] text-[10px]' : 'size-12 rounded-[14px] text-[11px]',
      )}
    >
      SOF
    </span>
  );
}

function FileRow({ firmware, onClear, locked }: { firmware: FirmwareRef; onClear: () => void; locked: boolean }) {
  return (
    <div className="flex items-center gap-3 rounded-panel bg-surface p-2 pr-2.5">
      <SofTile />
      <div className="min-w-0 flex-1">
        <p className="truncate font-mono text-[15px] font-medium text-ink">{firmware.name}</p>
        <p className="text-sm text-muted">{formatMb(firmware.sizeBytes)}</p>
      </div>
      <IconButton label="Убрать файл" tone="white" onClick={onClear} disabled={locked}>
        <X className="size-5" />
      </IconButton>
    </div>
  );
}

function RecentList({
  items,
  onSelect,
  disabled,
}: {
  items: FirmwareRef[];
  onSelect: (f: FirmwareRef) => void;
  disabled: boolean;
}) {
  return (
    <div>
      <p className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-muted">
        <History className="size-4" aria-hidden />
        Недавние
      </p>
      <ul className="flex flex-col gap-1">
        {items.map((f) => (
          <li key={f.id}>
            <button
              type="button"
              onClick={() => onSelect(f)}
              disabled={disabled}
              className="focus-ring flex min-h-12 w-full cursor-pointer items-center gap-3 rounded-2xl p-1.5 pr-3 text-left transition-all duration-200 hover:bg-surface active:scale-[0.99] disabled:pointer-events-none disabled:opacity-50"
            >
              <SofTile small />
              <span className="min-w-0 flex-1 truncate font-mono text-sm font-medium">{f.name}</span>
              <span className="shrink-0 text-sm text-muted">{formatMb(f.sizeBytes)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

interface ResultBannerProps {
  tone: 'success' | 'error';
  title: string;
  description?: string;
  /** Код ошибки quartus_pgm, например 209053 */
  code?: string;
  /** Ссылка под заголовком; у успешной прошивки её нет */
  actionLabel?: string;
  onAction?: () => void;
  /** описание — имя файла: моноширинным, как в строке выбранного файла */
  mono?: boolean;
}

function ResultBanner({ tone, title, description, code, actionLabel, onAction, mono = false }: ResultBannerProps) {
  const ok = tone === 'success';
  // та же форма, что у строки выбранного файла: серая подложка, плитка 48×48 слева
  return (
    <div role="status" className="flex items-start gap-3 rounded-panel bg-surface p-2 pr-3">
      <span
        aria-hidden
        className={cn(
          'inline-flex size-12 shrink-0 items-center justify-center rounded-[14px]',
          ok ? 'bg-[radial-gradient(100%_100%_at_0%_0%,#245c33,var(--color-night))] text-brand-light' : 'bg-danger text-white',
        )}
      >
        {ok ? <Check className="size-6" strokeWidth={2.25} /> : <X className="size-6" strokeWidth={2.25} />}
      </span>
      <div className={cn('min-w-0 flex-1', actionLabel ? 'py-0.5' : 'self-center')}>
        <p className={cn('text-[15px] font-semibold leading-6', ok ? 'text-ink' : 'text-danger')}>{title}</p>
        {description && (
          <p className={cn('text-sm leading-5 text-ink [overflow-wrap:anywhere]', mono && 'font-mono text-muted')}>
            {description}
            {code && <span className="ml-1.5 font-mono text-[13px] text-muted">#{code}</span>}
          </p>
        )}
        {actionLabel && (
          <button
            type="button"
            onClick={onAction}
            className="focus-ring -ml-1 inline-flex min-h-8 cursor-pointer items-center gap-1.5 rounded-lg px-1 text-sm font-medium text-muted underline-offset-4 transition-colors duration-200 hover:text-ink hover:underline"
          >
            <ScrollText className="size-4" aria-hidden />
            {actionLabel}
          </button>
        )}
      </div>
    </div>
  );
}
