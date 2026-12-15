import type { LogLine } from '../../api';
import type { FlashStatus } from '../../lib/flashReducer';
import { LogPanel, type LogState } from '../ui/LogPanel';
import { StatusBadge } from '../ui/StatusBadge';
import { Card, CardHeader } from '../ui/Card';

interface ResultPanelProps {
  status: FlashStatus;
  progress: number;
  lines: LogLine[];
  boardId: string;
}

const logState: Record<FlashStatus, LogState> = {
  idle: 'idle',
  uploading: 'idle',
  ready: 'idle',
  flashing: 'running',
  success: 'success',
  error: 'error',
};

export function ResultPanel({ status, progress, lines, boardId }: ResultPanelProps) {
  return (
    <Card id="flash-result" aria-labelledby="result-title" className="flex scroll-mt-24 flex-col gap-4">
      <CardHeader
        title="Журнал прошивки"
        titleId="result-title"
        aside={
          (status === 'flashing' && <StatusBadge kind="flashing" />) ||
          (status === 'success' && <StatusBadge kind="done" />) ||
          (status === 'error' && <StatusBadge kind="error" />)
        }
      />

      {status === 'flashing' && (
        <div className="flex items-center gap-4">
          <div
            role="progressbar"
            aria-label="Прогресс прошивки"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={progress}
            className="h-2.5 flex-1 overflow-hidden rounded-full bg-surface-strong"
          >
            <div
              className="h-full rounded-full bg-[linear-gradient(90deg,var(--color-brand),var(--color-brand-light))] transition-all duration-200"
              style={{ width: `${progress}%` }}
            />
          </div>
          <span className="w-10 text-right text-[15px] font-semibold tabular-nums">{progress}%</span>
        </div>
      )}

      {/* новый запуск прошивки (лог очищен) сбрасывает состояние прокрутки панели */}
      <LogPanel
        key={lines.length === 0 ? 'empty' : 'run'}
        lines={lines}
        state={logState[status]}
        downloadName={`quartus_pgm_stand${boardId}`}
      />
    </Card>
  );
}
