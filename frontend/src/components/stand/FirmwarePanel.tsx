import { Check, ChevronDown, History, ScrollText, X, Zap } from 'lucide-react';
import { Button, IconButton } from '../ui/Button';
import { Card, CardHeader } from '../ui/Card';
import { CodeTag } from '../ui/CodeTag';
import { FileDropzone } from './FileDropzone';
import { FIRMWARE_EXT, FIRMWARE_MAX_MB } from '../../lib/firmware';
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
      <CardHeader
        title="Прошивка"
        titleId="firmware-title"
        aside={
          <CodeTag>
            {FIRMWARE_EXT} · до {FIRMWARE_MAX_MB} МБ
          </CodeTag>
        }
      />

      {status === 'success' && (
        <ResultBanner tone="success" title="Плата прошита" actionLabel="Открыть лог" onAction={() => onShowLog()} />
      )}
      {status === 'error' && (
        <ResultBanner
          tone="error"
          title="Ошибка прошивки"
          description={error?.message ?? 'Проверьте модель ПЛИС'}
          code={error?.code}
          actionLabel="Показать в логе"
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
            <SofHint />
          </>
        ))}

      {finished ? (
        <div className="flex flex-col gap-2">
          <Button size="lg" fullWidth onClick={onFlash} disabled={disabled}>
            {status === 'success' ? 'Прошить снова' : 'Повторить'}
          </Button>
          <Button variant="muted" size="md" fullWidth onClick={onClear} disabled={disabled}>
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
          {flashing ? 'Идёт прошивка…' : 'Прошить плату'}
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
  actionLabel: string;
  onAction: () => void;
}

function ResultBanner({ tone, title, description, code, actionLabel, onAction }: ResultBannerProps) {
  const ok = tone === 'success';
  return (
    <div role="status" className={cn('flex items-start gap-3.5 rounded-panel p-4', ok ? 'bg-brand-soft' : 'bg-danger-soft')}>
      <span
        aria-hidden
        className={cn(
          'inline-flex size-11 shrink-0 items-center justify-center rounded-full',
          ok ? 'bg-brand text-ink' : 'bg-danger text-white',
        )}
      >
        {ok ? <Check className="size-5" strokeWidth={2.5} /> : <X className="size-5" strokeWidth={2.5} />}
      </span>
      <div className="min-w-0 flex-1">
        <p className={cn('text-[17px] font-bold leading-6', ok ? 'text-brand-text' : 'text-danger')}>{title}</p>
        {description && (
          <p className="mt-0.5 text-[15px] leading-5 text-ink [overflow-wrap:anywhere]">
            {description}
            {code && <span className="ml-1.5 font-mono text-[13px] text-muted">#{code}</span>}
          </p>
        )}
        <button
          type="button"
          onClick={onAction}
          className={cn(
            'focus-ring -ml-1 mt-1 inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-lg px-1 text-sm font-semibold underline-offset-4 transition-all duration-200 hover:underline',
            ok ? 'text-brand-text' : 'text-danger',
          )}
        >
          <ScrollText className="size-4" aria-hidden />
          {actionLabel}
        </button>
      </div>
    </div>
  );
}

/** Подсказка для первокурсников: откуда брать файл прошивки */
function SofHint() {
  return (
    <details className="group rounded-2xl text-sm text-muted">
      <summary className="focus-ring inline-flex min-h-9 cursor-pointer list-none items-center gap-1 rounded-lg px-1 font-semibold text-ink transition-colors duration-200 hover:text-brand-text [&::-webkit-details-marker]:hidden">
        Где найти файл .sof?
        <ChevronDown className="size-4 transition-transform duration-200 group-open:rotate-180" aria-hidden />
      </summary>
      <p className="mt-1 px-1 leading-5">
        Скомпилируйте проект в Quartus Prime — файл появится в папке проекта:{' '}
        <span className="font-mono text-[13px] text-ink">output_files/&lt;имя_проекта&gt;.sof</span>.
        Можно перетащить его прямо на страницу.
      </p>
    </details>
  );
}
