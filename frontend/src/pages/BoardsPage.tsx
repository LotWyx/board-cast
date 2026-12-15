import { useMemo, useState } from 'react';
import { Cpu, RotateCw } from 'lucide-react';
import { BoardCard } from '../components/boards/BoardCard';
import { SegmentedTabs, type TabOption } from '../components/boards/SegmentedTabs';
import { EmptyState } from '../components/ui/EmptyState';
import { Button } from '../components/ui/Button';
import { useBoards } from '../hooks/useBoards';
import { useSession } from '../session/SessionProvider';
import { useStartSession } from '../session/useStartSession';
import type { Board } from '../api';
import { cn } from '../lib/cn';

type Filter = 'all' | 'free';
type Group = 'mine' | 'free' | 'busy' | 'unavailable';

/** Группы в порядке показа: свой стенд, свободные, занятые, недоступные */
const GROUPS: { key: Group; title: string; dot: string }[] = [
  { key: 'mine', title: 'Ваш стенд', dot: 'bg-brand shadow-[0_0_0_4px_rgb(40_190_70/0.18)]' },
  { key: 'free', title: 'Свободные', dot: 'bg-brand shadow-[0_0_0_4px_rgb(40_190_70/0.18)]' },
  { key: 'busy', title: 'Заняты', dot: 'bg-busy-dot shadow-[0_0_0_4px_rgb(224_122_18/0.16)]' },
  { key: 'unavailable', title: 'Недоступны', dot: 'border-[1.5px] border-muted/70' },
];

function groupOf(board: Board, sessionBoardId: string | undefined): Group {
  if (board.id === sessionBoardId) return 'mine';
  if (board.status === 'free') return 'free';
  if (board.status === 'busy') return 'busy';
  return 'unavailable';
}

const grid = 'grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-5 lg:grid-cols-3 xl:grid-cols-4';

export function BoardsPage() {
  const { boards, loading, error, reload } = useBoards();
  const { session } = useSession();
  const { start, startingId, switchDialog } = useStartSession();
  const [filter, setFilter] = useState<Filter>('all');

  const groups = useMemo(() => {
    const byGroup = new Map<Group, Board[]>(GROUPS.map((g) => [g.key, []]));
    for (const board of boards) byGroup.get(groupOf(board, session?.boardId))!.push(board);
    return GROUPS.map((g) => ({ ...g, boards: byGroup.get(g.key)! }))
      .filter((g) => g.boards.length > 0)
      .filter((g) => filter === 'all' || g.key === 'free' || g.key === 'mine');
  }, [boards, filter, session]);

  // ближайшее освобождение среди занятых (время в формате «чч:мм» сравнивается как строка)
  const nearest =
    boards
      .filter((b) => b.status === 'busy' && b.freeAt)
      .map((b) => b.freeAt!)
      .sort()[0] ?? '—';
  const freeCount = boards.filter((b) => b.status === 'free').length;

  const filters: TabOption<Filter>[] = [
    { value: 'all', label: 'Все', count: loading ? undefined : boards.length },
    { value: 'free', label: 'Свободные', count: loading ? undefined : freeCount },
  ];

  const card = (board: Board) => (
    <li key={board.id}>
      <BoardCard
        board={board}
        mine={board.id === session?.boardId}
        switching={session !== null && board.id !== session.boardId}
        starting={startingId === board.id}
        onStart={start}
      />
    </li>
  );

  return (
    <>
      <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <h1 className="text-[44px] font-bold leading-none tracking-[-0.04em] sm:text-[52px]">Платы</h1>
        <SegmentedTabs label="Фильтр плат" options={filters} value={filter} onChange={setFilter} className="w-full sm:w-auto" />
      </div>

      {error ? (
        <EmptyState
          className="mt-8"
          variant="dashed"
          icon={<Cpu className="size-6" />}
          title={error}
          action={
            <Button variant="outline" onClick={() => void reload()} leftIcon={<RotateCw className="size-[18px]" />}>
              Повторить
            </Button>
          }
        />
      ) : loading ? (
        <ul aria-busy className={cn(grid, 'mt-6 sm:mt-8')}>
          {Array.from({ length: 8 }, (_, i) => (
            <li key={i} className="h-[300px] animate-pulse rounded-card bg-white/70" />
          ))}
        </ul>
      ) : groups.length > 0 ? (
        <div className="mt-6 flex flex-col gap-8 sm:mt-8 sm:gap-10">
          {groups.map((g) => (
            <section key={g.key} aria-labelledby={`group-${g.key}`}>
              <h2 id={`group-${g.key}`} className="mb-4 flex items-center gap-3 text-[22px] font-bold tracking-[-0.01em]">
                <span aria-hidden className={cn('size-2.5 rounded-full', g.dot)} />
                {g.title}
                <span className="rounded-full bg-white px-2.5 py-0.5 text-[15px] font-semibold text-muted shadow-[0_2px_8px_rgb(20_20_20/0.06)]">
                  {g.boards.length}
                </span>
              </h2>
              <ul className={grid}>{g.boards.map(card)}</ul>
            </section>
          ))}
        </div>
      ) : (
        <EmptyState
          className="mt-8"
          variant="dashed"
          icon={<Cpu className="size-6" />}
          title={boards.length ? 'Все платы заняты' : 'Плат пока нет'}
          description={
            boards.length ? (
              <>
                Ближайшая освободится в <span className="font-mono">{nearest}</span>
              </>
            ) : undefined
          }
          action={
            boards.length ? (
              <Button variant="outline" onClick={() => setFilter('all')}>
                Показать все
              </Button>
            ) : undefined
          }
        />
      )}
      {switchDialog}
    </>
  );
}
