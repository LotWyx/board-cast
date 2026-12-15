import { useCallback, useEffect, useRef, useState } from 'react';
import { Download, RotateCw } from 'lucide-react';
import { api, type AdminBoard, type BoardVisit, type VisitFilter, type VisitStats } from '../../api';
import { clock, downloadCsv, END_REASON_LABEL, formatSpan, periodStart, ROLE_LABEL, type Period } from '../../lib/admin';
import { cn } from '../../lib/cn';
import { plural } from '../../lib/format';
import { useNow } from '../../hooks/useNow';
import { SegmentedTabs, type TabOption } from '../boards/SegmentedTabs';
import { Card } from '../ui/Card';
import { AdminMark, Chip, Dot, Empty, MoreFooter, row, td, th, ToolbarIcon, ToolbarSearch, ToolbarSelect } from './journalUi';

const PAGE = 50;
const POLL_MS = 15_000;

type View = 'sessions' | 'people';

const views: TabOption<View>[] = [
  { value: 'sessions', label: 'Сеансы' },
  { value: 'people', label: 'По пользователям' },
];
const periods: TabOption<Period>[] = [
  { value: 'today', label: 'Сегодня' },
  { value: 'week', label: '7 дней' },
  { value: 'month', label: '30 дней' },
  { value: 'all', label: 'Всё время' },
];

/**
 * Журнал подключений: кто, к какому стенду, во сколько подключился и сколько работал.
 * initialBoardId — открыть сразу историю одного стенда (за всё время).
 */
export function VisitsAdmin({ initialBoardId }: { initialBoardId?: number } = {}) {
  const now = useNow();
  const [view, setView] = useState<View>('sessions');
  const [period, setPeriod] = useState<Period>(initialBoardId ? 'all' : 'today');
  const [boardId, setBoardId] = useState(initialBoardId ? String(initialBoardId) : '');
  const [query, setQuery] = useState('');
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
    }),
    [period, boardId, person, query],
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
        ['ФИО', 'Почта', 'Роль', 'Стенд', 'Начало', 'Окончание', 'Минут', 'Прошивок', 'Причина завершения'],
        visits.items.map((v) => [
          v.user.fullName,
          v.user.login,
          ROLE_LABEL[v.user.role],
          v.boardCode,
          new Date(v.startedAt).toLocaleString('ru-RU'),
          v.endedAt ? new Date(v.endedAt).toLocaleString('ru-RU') : 'активен',
          Math.round(live(v) / 60),
          v.flashes,
          v.endReason ? END_REASON_LABEL[v.endReason] : '',
        ]),
      );
    } else if (stats) {
      downloadCsv(
        `vremya-za-stendami-${stamp}.csv`,
        ['ФИО', 'Почта', 'Роль', 'Сеансов', 'Минут за стендами', 'Прошивок', 'Последнее подключение'],
        stats.map((s) => [
          s.user.fullName,
          s.user.login,
          ROLE_LABEL[s.user.role],
          s.sessions,
          Math.round(s.seconds / 60),
          s.flashes,
          new Date(s.lastStartedAt).toLocaleString('ru-RU'),
        ]),
      );
    }
  };

  const loading = view === 'sessions' ? visits === null : stats === null;
  const boardName = (code: string) => {
    const b = boards.find((x) => x.code === code);
    return b ? `Стенд ${b.uiId}` : code;
  };
  const pickPerson = (u: { id: number; fullName: string; login: string }) => {
    setPerson({ id: u.id, name: u.fullName || u.login });
    setView('sessions');
  };

  const userCell = (u: BoardVisit['user']) => (
    <>
      <button
        type="button"
        onClick={() => pickPerson(u)}
        className="focus-ring cursor-pointer rounded text-left font-semibold hover:underline"
        title="Показать сеансы пользователя"
      >
        {u.fullName || u.login}
      </button>
      <span className="mt-0.5 flex flex-wrap items-center gap-2 text-sm text-muted">
        {u.login}
        {u.role === 'admin' && <AdminMark />}
      </span>
    </>
  );

  const ended = (v: BoardVisit) =>
    v.active ? (
      <Dot tone="brand">Работает сейчас</Dot>
    ) : (
      <>
        <span className="whitespace-nowrap">{v.endedAt && clock(v.endedAt)}</span>
        <span className="mt-0.5 block text-sm text-muted">
          {v.endReason && END_REASON_LABEL[v.endReason]}
          {v.endedBy && v.endedBy !== v.user.login && ` (${v.endedBy})`}
        </span>
      </>
    );

  const duration = (v: BoardVisit) => formatSpan(live(v));

  return (
    <>
      {/* фильтры — на сером фоне, как на странице «Стенды» */}
      <div className="flex flex-wrap items-center gap-3">
        <SegmentedTabs label="Период" options={periods} value={period} onChange={setPeriod} className="w-full lg:w-auto" />
        <ToolbarSelect
          label="Стенд"
          value={boardId}
          onChange={setBoardId}
          options={[['', 'Все стенды'], ...boards.map((b): [string, string] => [String(b.id), `Стенд ${b.uiId}`])]}
          className="min-w-[180px] flex-1 lg:w-[200px] lg:flex-none"
        />
        <div className="flex basis-full gap-3 sm:min-w-[300px] sm:flex-[2_1_0%]">
          <ToolbarSearch
            value={query}
            onChange={setQuery}
            placeholder="ФИО, адрес электронной почты или код платы"
            shortPlaceholder="Поиск"
            className="min-w-0 flex-1"
          />
          <ToolbarIcon label="Обновить" onClick={() => void load()}>
            <RotateCw className="size-5" />
          </ToolbarIcon>
          <ToolbarIcon label="Скачать CSV" onClick={exportCsv} disabled={loading}>
            <Download className="size-5" />
          </ToolbarIcon>
        </div>
      </div>

      <Card className="mt-5">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <SegmentedTabs
            label="Вид"
            options={views}
            value={view}
            onChange={setView}
            compact
            className="bg-surface shadow-none max-sm:w-full"
          />
          {person && <Chip onClear={() => setPerson(null)}>{person.name}</Chip>}
          {error && <span className="ml-auto text-sm font-medium text-danger">Не удалось обновить данные</span>}
        </div>

        {loading ? (
          <div aria-busy className="h-64 animate-pulse rounded-panel bg-surface" />
        ) : view === 'sessions' && visits ? (
          visits.items.length === 0 ? (
            <Empty>За выбранный период подключений нет.</Empty>
          ) : (
            <>
              {/* телефон — списком */}
              <ul className="md:hidden">
                {visits.items.map((v) => (
                  <li key={v.id} className="border-t border-ink/[0.06] py-4 first:border-t-0 first:pt-0">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">{userCell(v.user)}</div>
                      <span className="shrink-0 font-semibold tabular-nums">{duration(v)}</span>
                    </div>
                    <div className="mt-2.5 flex flex-wrap items-center gap-2 text-sm">
                      <span className="rounded-full bg-surface px-3 py-1 font-semibold">{boardName(v.boardCode)}</span>
                      <span className="text-muted">
                        {clock(v.startedAt)}
                        {v.endedAt && ` – ${clock(v.endedAt)}`}
                      </span>
                      {v.active && <Dot tone="brand">Работает сейчас</Dot>}
                    </div>
                    {!v.active && v.endReason && <p className="mt-1.5 text-sm text-muted">{END_REASON_LABEL[v.endReason]}</p>}
                  </li>
                ))}
              </ul>
              {/* компьютер — таблицей */}
              <div className="overflow-x-auto max-md:hidden">
                <table className="w-full border-collapse text-[15px]">
                  <thead>
                    <tr>
                      <th scope="col" className={th}>
                        Пользователь
                      </th>
                      <th scope="col" className={th}>
                        Стенд
                      </th>
                      <th scope="col" className={th}>
                        Начало
                      </th>
                      <th scope="col" className={th}>
                        Окончание
                      </th>
                      <th scope="col" className={cn(th, 'text-right')}>
                        Длительность
                      </th>
                      <th scope="col" className={cn(th, 'text-right')}>
                        Прошивок
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {visits.items.map((v) => (
                      <tr key={v.id} className={row}>
                        <td className={td}>{userCell(v.user)}</td>
                        <td className={cn(td, 'whitespace-nowrap font-semibold')} title={v.boardCode}>
                          {boardName(v.boardCode)}
                        </td>
                        <td className={cn(td, 'whitespace-nowrap')}>{clock(v.startedAt)}</td>
                        <td className={td}>{ended(v)}</td>
                        <td
                          className={cn(td, 'whitespace-nowrap text-right tabular-nums')}
                          title={`Последнее действие: ${clock(v.lastActivityAt)}`}
                        >
                          {duration(v)}
                        </td>
                        <td className={cn(td, 'text-right tabular-nums')}>{v.flashes}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <MoreFooter shown={visits.items.length} total={visits.total} onMore={() => void load(shown.current + PAGE)} />
            </>
          )
        ) : stats && stats.length === 0 ? (
          <Empty>За выбранный период подключений нет.</Empty>
        ) : (
          stats && (
            <>
              <ul className="md:hidden">
                {stats.map((s) => (
                  <li key={s.user.id} className="border-t border-ink/[0.06] py-4 first:border-t-0 first:pt-0">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">{userCell(s.user)}</div>
                      <span className="shrink-0 font-semibold">{formatSpan(s.seconds)}</span>
                    </div>
                    <div className="mt-2.5 flex flex-wrap items-center gap-2 text-sm text-muted">
                      <span className="rounded-full bg-surface px-3 py-1 font-semibold text-ink">
                        {s.sessions} {plural(s.sessions, 'сеанс', 'сеанса', 'сеансов')}
                      </span>
                      <span className="rounded-full bg-surface px-3 py-1 font-semibold text-ink">
                        {s.flashes} {plural(s.flashes, 'прошивка', 'прошивки', 'прошивок')}
                      </span>
                      {s.active && <Dot tone="brand">Работает сейчас</Dot>}
                    </div>
                  </li>
                ))}
              </ul>
              <div className="overflow-x-auto max-md:hidden">
                <table className="w-full border-collapse text-[15px]">
                  <thead>
                    <tr>
                      <th scope="col" className={th}>
                        Пользователь
                      </th>
                      <th scope="col" className={cn(th, 'text-right')}>
                        Сеансов
                      </th>
                      <th scope="col" className={cn(th, 'text-right')}>
                        Время за стендами
                      </th>
                      <th scope="col" className={cn(th, 'text-right')}>
                        Прошивок
                      </th>
                      <th scope="col" className={th}>
                        Последнее подключение
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.map((s) => (
                      <tr key={s.user.id} className={row}>
                        <td className={td}>{userCell(s.user)}</td>
                        <td className={cn(td, 'text-right tabular-nums')}>{s.sessions}</td>
                        <td className={cn(td, 'whitespace-nowrap text-right font-semibold')}>{formatSpan(s.seconds)}</td>
                        <td className={cn(td, 'text-right tabular-nums')}>{s.flashes}</td>
                        <td className={cn(td, 'whitespace-nowrap')}>
                          {s.active ? <Dot tone="brand">Работает сейчас</Dot> : clock(s.lastStartedAt)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )
        )}
      </Card>
    </>
  );
}
