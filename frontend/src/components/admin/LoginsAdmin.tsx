import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, RotateCw } from 'lucide-react';
import { api, type LoginEvent, type LoginFilter, type LoginRecord } from '../../api';
import { clock, downloadCsv, LOGIN_EVENT_LABEL, periodStart, type Period } from '../../lib/admin';
import { cn } from '../../lib/cn';
import { SegmentedTabs, type TabOption } from '../boards/SegmentedTabs';
import { Pill, type PillTone } from '../ui/Pill';
import { Button } from '../ui/Button';
import { SearchField } from '../ui/SearchField';
import { SelectField } from '../ui/SelectField';

const PAGE = 50;
const POLL_MS = 15_000;

const periods: TabOption<Period>[] = [
  { value: 'today', label: 'Сегодня' },
  { value: 'week', label: '7 дней' },
  { value: 'month', label: '30 дней' },
  { value: 'all', label: 'Всё время' },
];

const eventTone: Record<LoginEvent, PillTone> = { login: 'brand', failed: 'danger', logout: 'muted' };

const th = 'whitespace-nowrap px-4 py-3 text-left text-sm font-semibold text-muted';
const td = 'px-4 py-3 align-top';

/** Браузер и ОС из User-Agent — коротко, для таблицы */
export function shortAgent(ua: string): string {
  if (!ua) return '—';
  const browser = /Edg\//.test(ua)
    ? 'Edge'
    : /YaBrowser\//.test(ua)
      ? 'Яндекс Браузер'
      : /OPR\//.test(ua)
        ? 'Opera'
        : /Firefox\//.test(ua)
          ? 'Firefox'
          : /Chrome\//.test(ua)
            ? 'Chrome'
            : /Safari\//.test(ua)
              ? 'Safari'
              : null;
  const os = /Android/.test(ua)
    ? 'Android'
    : /iPhone|iPad/.test(ua)
      ? 'iOS'
      : /Windows/.test(ua)
        ? 'Windows'
        : /Mac OS X|Macintosh/.test(ua)
          ? 'macOS'
          : /Linux/.test(ua)
            ? 'Linux'
            : null;
  return [browser, os].filter(Boolean).join(', ') || ua.slice(0, 40);
}

/** Журнал входов на сайт: кто, когда, откуда; неудачные попытки */
export function LoginsAdmin() {
  const [period, setPeriod] = useState<Period>('today');
  const [event, setEvent] = useState<'' | LoginEvent>('');
  const [query, setQuery] = useState('');
  const [data, setData] = useState<{ items: LoginRecord[]; total: number } | null>(null);
  const [error, setError] = useState(false);
  const shown = useRef(PAGE);

  const filter = useCallback(
    (): LoginFilter => ({ from: periodStart(period), event: event || undefined, q: query }),
    [period, event, query],
  );

  const load = useCallback(
    async (limit = shown.current) => {
      try {
        setData(await api.admin.logins({ ...filter(), limit, offset: 0 }));
        shown.current = Math.max(PAGE, limit);
        setError(false);
      } catch {
        setError(true);
      }
    },
    [filter],
  );

  useEffect(() => {
    shown.current = PAGE;
    const id = window.setTimeout(() => void load(PAGE), query ? 300 : 0);
    return () => window.clearTimeout(id);
  }, [load, query]);

  useEffect(() => {
    const id = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(id);
  }, [load]);

  const exportCsv = () => {
    if (!data) return;
    downloadCsv(
      `vhody-${new Date().toISOString().slice(0, 10)}.csv`,
      ['Когда', 'Событие', 'Логин', 'ФИО', 'IP', 'Браузер'],
      data.items.map((l) => [
        new Date(l.at).toLocaleString('ru-RU'),
        LOGIN_EVENT_LABEL[l.event],
        l.login,
        l.user?.fullName ?? '',
        l.ip ?? '',
        l.userAgent,
      ]),
    );
  };

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:flex-wrap lg:items-end">
        <SegmentedTabs label="Период" options={periods} value={period} onChange={setPeriod} />
        <SelectField
          label="Событие"
          value={event}
          onChange={(v) => setEvent(v as '' | LoginEvent)}
          options={[['', 'Все события'], ['login', 'Входы'], ['failed', 'Неудачные попытки'], ['logout', 'Выходы']]}
          className="lg:w-[220px]"
        />
        <SearchField value={query} onChange={setQuery} placeholder="Логин, ФИО или IP" />
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <span className="flex-1" />
        {error && <span className="text-sm font-medium text-danger">Не удалось обновить</span>}
        <Button variant="outline" size="sm" onClick={() => void load()} leftIcon={<RotateCw className="size-4" />}>
          Обновить
        </Button>
        <Button variant="outline" size="sm" onClick={exportCsv} disabled={!data} leftIcon={<Download className="size-4" />}>
          CSV
        </Button>
      </div>

      {!data ? (
        <div aria-busy className="h-64 animate-pulse rounded-panel bg-surface" />
      ) : data.items.length === 0 ? (
        <p className="py-10 text-center text-base text-muted">За этот период входов нет</p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-panel border border-ink/10">
            <table className="w-full border-collapse text-[15px]">
              <thead className="bg-surface">
                <tr>
                  <th scope="col" className={th}>Когда</th>
                  <th scope="col" className={th}>Событие</th>
                  <th scope="col" className={th}>Кто</th>
                  <th scope="col" className={th}>IP</th>
                  <th scope="col" className={th}>Браузер</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((l) => (
                  <tr key={l.id} className={cn('border-t border-ink/[0.07]', l.event === 'failed' && 'bg-danger-soft/40')}>
                    <td className={cn(td, 'whitespace-nowrap')}>{clock(l.at)}</td>
                    <td className={td}>
                      <Pill tone={eventTone[l.event]}>{LOGIN_EVENT_LABEL[l.event]}</Pill>
                    </td>
                    <td className={td}>
                      <span className="block font-semibold">{l.user?.fullName || l.login}</span>
                      <span className="font-mono text-sm text-muted">
                        {l.login}
                        {!l.user && ' · такого аккаунта нет'}
                      </span>
                    </td>
                    <td className={cn(td, 'whitespace-nowrap font-mono text-sm')}>{l.ip ?? '—'}</td>
                    <td className={cn(td, 'whitespace-nowrap')} title={l.userAgent || undefined}>
                      {shortAgent(l.userAgent)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between gap-3 text-sm text-muted">
            <span>
              Показано {data.items.length} из {data.total}
            </span>
            {data.items.length < data.total && (
              <Button variant="outline" size="sm" onClick={() => void load(shown.current + PAGE)}>
                Показать ещё
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}
