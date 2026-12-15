import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, RotateCw, X } from 'lucide-react';
import { api, type AdminBoard, type BoardVisit, type VisitFilter, type VisitStats } from '../../api';
import { clock, downloadCsv, END_REASON_LABEL, formatSpan, periodStart, ROLE_LABEL, type Period } from '../../lib/admin';
import { cn } from '../../lib/cn';
import { formatDuration } from '../../lib/format';
import { useNow } from '../../hooks/useNow';
import { SegmentedTabs, type TabOption } from '../boards/SegmentedTabs';
import { Pill } from '../ui/Pill';
import { Button } from '../ui/Button';
import { Checkbox } from '../ui/Checkbox';
import { SearchField } from '../ui/SearchField';
import { SelectField } from '../ui/SelectField';

const PAGE = 50;
const POLL_MS = 15_000;

type View = 'sessions' | 'people';

const views: TabOption<View>[] = [
  { value: 'sessions', label: 'Сеансы' },
  { value: 'people', label: 'По людям' },
];
const periods: TabOption<Period>[] = [
  { value: 'today', label: 'Сегодня' },
  { value: 'week', label: '7 дней' },
  { value: 'month', label: '30 дней' },
  { value: 'all', label: 'Всё время' },
];

const th = 'whitespace-nowrap px-4 py-3 text-left text-sm font-semibold text-muted';
const td = 'px-4 py-3 align-top';

/** Журнал подключений: кто, к какому стенду, во сколько подключился и сколько работал */
export function VisitsAdmin() {
  const now = useNow();
  const [view, setView] = useState<View>('sessions');
  const [period, setPeriod] = useState<Period>('today');
  const [boardId, setBoardId] = useState('');
  const [query, setQuery] = useState('');
  const [onlyActive, setOnlyActive] = useState(false);
  const [person, setPerson] = useState<{ id: number; name: string } | null>(null);
  const [boards, setBoards] = useState<AdminBoard[]>([]);
  const [visits, setVisits] = useState<{ items: BoardVisit[]; total: number } | null>(null);
  const [stats, setStats] = useState<VisitStats[] | null>(null);
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const [error, setError] = useState(false);
  const shown = useRef(PAGE);

  useEffect(() => {
    api.admin.boards().then(setBoards, () => {});
  }, []);

  const filter = useCallback(
    (): VisitFilter => ({
      from: periodStart(period),
      boardId: boardId ? Number(boardId) : undefined,
      userId: person?.id,
      q: query,
      active: onlyActive || undefined,
    }),
    [period, boardId, person, query, onlyActive],
  );

  const load = useCallback(
    async (limit = shown.current) => {
      try {
        if (view === 'sessions') {
          const data = await api.admin.visits({ ...filter(), limit, offset: 0 });
          shown.current = Math.max(PAGE, limit);
          setVisits(data);
        } else {
          setStats(await api.admin.visitStats(filter()));
        }
        setFetchedAt(Date.now());
        setError(false);
      } catch {
        setError(true);
      }
    },
    [view, filter],
  );

  // фильтры меняются при вводе: запрос — после паузы
  useEffect(() => {
    shown.current = PAGE;
    const id = window.setTimeout(() => void load(PAGE), query ? 300 : 0);
    return () => window.clearTimeout(id);
  }, [load, query]);

  useEffect(() => {
    const id = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(id);
  }, [load]);

  // длительность идущих сеансов растёт между запросами
  const live = (v: BoardVisit) => (v.active ? v.seconds + (now - fetchedAt) / 1000 : v.seconds);

  const exportCsv = () => {
    const stamp = new Date().toISOString().slice(0, 10);
    if (view === 'sessions' && visits) {
      downloadCsv(
        `podklyucheniya-${stamp}.csv`,
        ['ФИО', 'Логин', 'Роль', 'Стенд', 'Подключился', 'Отключился', 'Минут', 'Прошивок', 'Чем закончилось'],
        visits.items.map((v) => [
          v.user.fullName, v.user.login, ROLE_LABEL[v.user.role], v.boardCode,
          new Date(v.startedAt).toLocaleString('ru-RU'),
          v.endedAt ? new Date(v.endedAt).toLocaleString('ru-RU') : 'работает',
          Math.round(live(v) / 60), v.flashes, v.endReason ? END_REASON_LABEL[v.endReason] : '',
        ]),
      );
    } else if (stats) {
      downloadCsv(
        `vremya-za-stendami-${stamp}.csv`,
        ['ФИО', 'Логин', 'Роль', 'Сеансов', 'Минут за стендами', 'Прошивок', 'Последнее подключение'],
        stats.map((s) => [s.user.fullName, s.user.login, ROLE_LABEL[s.user.role], s.sessions, Math.round(s.seconds / 60), s.flashes,
          new Date(s.lastStartedAt).toLocaleString('ru-RU')]),
      );
    }
  };

  const loading = view === 'sessions' ? visits === null : stats === null;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:flex-wrap lg:items-end">
        <SegmentedTabs label="Вид" options={views} value={view} onChange={setView} />
        <SegmentedTabs label="Период" options={periods} value={period} onChange={setPeriod} />
        <SelectField
          label="Стенд"
          value={boardId}
          onChange={setBoardId}
          options={[['', 'Все стенды'], ...boards.map((b): [string, string] => [String(b.id), `Стенд ${b.uiId} · ${b.code}`])]}
          className="lg:w-[220px]"
        />
        <SearchField value={query} onChange={setQuery} placeholder="ФИО, логин или код платы" />
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {view === 'sessions' && (
          <Checkbox label="Только идущие сейчас" checked={onlyActive} onChange={(e) => setOnlyActive(e.target.checked)} />
        )}
        {person && (
          <button
            type="button"
            onClick={() => setPerson(null)}
            className="focus-ring inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full bg-ink px-4 text-[15px] font-semibold text-white"
          >
            {person.name}
            <X className="size-4" aria-label="Сбросить" />
          </button>
        )}
        <span className="flex-1" />
        {error && <span className="text-sm font-medium text-danger">Не удалось обновить</span>}
        <Button variant="outline" size="sm" onClick={() => void load()} leftIcon={<RotateCw className="size-4" />}>
          Обновить
        </Button>
        <Button variant="outline" size="sm" onClick={exportCsv} disabled={loading} leftIcon={<Download className="size-4" />}>
          CSV
        </Button>
      </div>

      {loading ? (
        <div aria-busy className="h-64 animate-pulse rounded-panel bg-surface" />
      ) : view === 'sessions' && visits ? (
        visits.items.length === 0 ? (
          <p className="py-10 text-center text-base text-muted">За этот период подключений нет</p>
        ) : (
          <>
            <div className="overflow-x-auto rounded-panel border border-ink/10">
              <table className="w-full border-collapse text-[15px]">
                <thead className="bg-surface">
                  <tr>
                    <th scope="col" className={th}>Кто</th>
                    <th scope="col" className={th}>Стенд</th>
                    <th scope="col" className={th}>Подключился</th>
                    <th scope="col" className={th}>Отключился</th>
                    <th scope="col" className={cn(th, 'text-right')}>Длительность</th>
                    <th scope="col" className={cn(th, 'text-right')}>Прошивок</th>
                  </tr>
                </thead>
                <tbody>
                  {visits.items.map((v) => (
                    <tr key={v.id} className={cn('border-t border-ink/[0.07]', v.active && 'bg-brand-soft/50')}>
                      <td className={td}>
                        <button
                          type="button"
                          onClick={() => setPerson({ id: v.user.id, name: v.user.fullName || v.user.login })}
                          className="focus-ring cursor-pointer rounded text-left font-semibold hover:underline"
                          title="Показать только этого человека"
                        >
                          {v.user.fullName || v.user.login}
                        </button>
                        <span className="block text-sm text-muted">
                          {v.user.login}
                          {v.user.role === 'admin' && ' · администратор'}
                        </span>
                      </td>
                      <td className={cn(td, 'whitespace-nowrap font-mono text-sm')}>{v.boardCode}</td>
                      <td className={cn(td, 'whitespace-nowrap')}>{clock(v.startedAt)}</td>
                      <td className={td}>
                        {v.active ? (
                          <Pill tone="brand">Работает сейчас</Pill>
                        ) : (
                          <>
                            <span className="whitespace-nowrap">{v.endedAt && clock(v.endedAt)}</span>
                            <span className="block text-sm text-muted">
                              {v.endReason && END_REASON_LABEL[v.endReason]}
                              {v.endedBy && v.endedBy !== v.user.login && ` (${v.endedBy})`}
                            </span>
                          </>
                        )}
                      </td>
                      <td className={cn(td, 'whitespace-nowrap text-right', v.active && 'font-mono tabular-nums')} title={`Последнее действие: ${clock(v.lastActivityAt)}`}>
                        {v.active ? formatDuration(live(v)) : formatSpan(v.seconds)}
                      </td>
                      <td className={cn(td, 'text-right tabular-nums')}>{v.flashes}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between gap-3 text-sm text-muted">
              <span>
                Показано {visits.items.length} из {visits.total}
              </span>
              {visits.items.length < visits.total && (
                <Button variant="outline" size="sm" onClick={() => void load(shown.current + PAGE)}>
                  Показать ещё
                </Button>
              )}
            </div>
          </>
        )
      ) : stats && stats.length === 0 ? (
        <p className="py-10 text-center text-base text-muted">За этот период подключений нет</p>
      ) : (
        stats && (
          <div className="overflow-x-auto rounded-panel border border-ink/10">
            <table className="w-full border-collapse text-[15px]">
              <thead className="bg-surface">
                <tr>
                  <th scope="col" className={th}>Кто</th>
                  <th scope="col" className={cn(th, 'text-right')}>Сеансов</th>
                  <th scope="col" className={cn(th, 'text-right')}>Время за стендами</th>
                  <th scope="col" className={cn(th, 'text-right')}>Прошивок</th>
                  <th scope="col" className={th}>Последнее подключение</th>
                </tr>
              </thead>
              <tbody>
                {stats.map((s) => (
                  <tr key={s.user.id} className="border-t border-ink/[0.07]">
                    <td className={td}>
                      <button
                        type="button"
                        onClick={() => {
                          setPerson({ id: s.user.id, name: s.user.fullName || s.user.login });
                          setView('sessions');
                        }}
                        className="focus-ring cursor-pointer rounded text-left font-semibold hover:underline"
                        title="Сеансы этого человека"
                      >
                        {s.user.fullName || s.user.login}
                      </button>
                      <span className="block text-sm text-muted">
                        {s.user.login}
                        {s.user.role === 'admin' && ' · администратор'}
                      </span>
                    </td>
                    <td className={cn(td, 'text-right tabular-nums')}>{s.sessions}</td>
                    <td className={cn(td, 'whitespace-nowrap text-right font-semibold')}>{formatSpan(s.seconds)}</td>
                    <td className={cn(td, 'text-right tabular-nums')}>{s.flashes}</td>
                    <td className={cn(td, 'whitespace-nowrap')}>
                      {clock(s.lastStartedAt)}
                      {s.active && <Pill tone="brand" className="ml-2">сейчас за стендом</Pill>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </div>
  );
}
