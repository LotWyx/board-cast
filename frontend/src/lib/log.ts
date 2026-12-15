import type { LogLine } from '../api/types';

export interface LogError {
  /** Номер строки в логе — чтобы прокрутить к ней */
  index: number;
  /** Текст без служебного префикса «Error (209053):» */
  message: string;
  code?: string;
}

/** Первая строка ошибки quartus_pgm в логе — её показываем в баннере вместо общего «Ошибка прошивки» */
export function firstError(lines: LogLine[]): LogError | null {
  const index = lines.findIndex((l) => l.tone === 'error');
  if (index < 0) return null;
  const text = lines[index].text.trim();
  const m = /^Error(?:\s*\((\d+)\))?:\s*(.*)$/i.exec(text);
  return m ? { index, code: m[1], message: m[2] || text } : { index, message: text };
}

/** Одна строка вывода quartus_pgm или скрипта проверки → строка лога с подсветкой */
export function toLogLine(text: string, ok = true): LogLine {
  if (/^\s*error\b/i.test(text)) return { text, tone: 'error' };
  if (ok && /\b(successful|successfully|succeeded)\b/i.test(text)) return { text, tone: 'success' };
  if (/^\s*warning\b/i.test(text)) return { text, tone: 'default' };
  return { text, tone: 'muted' };
}

/** Вывод quartus_pgm → строки лога с подсветкой */
export function toLogLines(output: string, ok: boolean): LogLine[] {
  return output
    .split(/\r?\n/)
    .map((text) => text.trimEnd())
    .filter((text) => text.trim() !== '')
    .map((text) => toLogLine(text, ok));
}
