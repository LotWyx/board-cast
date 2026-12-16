import { useMemo, useState } from 'react';
import { Cpu, RotateCw } from 'lucide-react';
import { BoardCard } from '../components/boards/BoardCard';
import { SegmentedTabs, type TabOption } from '../components/boards/SegmentedTabs';
import { EmptyState } from '../components/ui/EmptyState';
import { Button } from '../components/ui/Button';
import { useBoards } from '../hooks/useBoards';
import { useSession } from '../session/SessionProvider';
import { Tour } from '../components/onboarding/Tour';
import { BOARDS_TOUR } from '../components/onboarding/steps';
import { useStartSession } from '../session/useStartSession';
import type { Board } from '../api';
import { cn } from '../lib/cn';
import { AdminBoardsProvider } from '../hooks/useAdminBoards';
import { BoardsBulkMenu } from '../components/admin/BoardDetails';

type Filter = 'all' | 'free' | 'disabled';
/** Значение фильтра «все типы плат» */
const ALL_FAMILIES = '*';

const grid = 'grid grid-cols-1 gap-4 sm:grid-cols-2 sm:gap-5 lg:grid-cols-3 xl:grid-cols-4';

/** Администратору — те же «Стенды» плюс управление: панель у каждой карточки и общие действия */
export function BoardsPage() {
  const { user } = useSession();
  return user?.role === 'admin' ? (
    <AdminBoardsProvider>
      <BoardsList admin />
    </AdminBoardsProvider>
  ) : (
    <BoardsList admin={false} />
  );
}

function BoardsList({ admin }: { admin: boolean }) {
  const { boards, loading, error, reload } = useBoards();
  const { session, user } = useSession();
  const { start, startingId, switchDialog } = useStartSession();
  const [filter, setFilter] = useState<Filter>('all');
  // семейства ПЛИС: если плат разных типов несколько — фильтр по типу и подпись на карточке
  const families = useMemo(
    () => [...new Set(boards.map((b) => b.family ?? b.chip))].sort((a, b) => a.localeCompare(b, 'ru')),
    [boards],
  );
  const [family, setFamily] = useState<string>(ALL_FAMILIES);
  const mixed = families.length > 1;
  // выбранный тип мог пропасть из списка (стенд удалили) — тогда показываем все
  const shownFamily = mixed && families.includes(family) ? family : ALL_FAMILIES;

  // одна общая сетка по порядку номеров; свой стенд — первым
  const shown = useMemo(() => {
    const mineId = session?.boardId;
    const list = boards.filter(
      (b) =>
        (shownFamily === ALL_FAMILIES || (b.family ?? b.chip) === shownFamily) &&
        (filter === 'all'
          ? true
          : filter === 'disabled'
            ? b.status === 'disabled'
            : (b.status === 'free' && !b.cooldownUntil) || b.id === mineId),
    );
    return [...list.filter((b) => b.id === mineId), ...list.filter((b) => b.id !== mineId)];
  }, [boards, filter, session, shownFamily]);

  // ближайшее освобождение среди занятых (время в формате «чч:мм» сравнивается как строка)
  const nearest = boards
    .filter((b) => b.status === 'busy' && b.freeAt)
    .map((b) => b.freeAt!)
    .sort()[0];
  // свои недавние стенды: занять снова можно с указанного времени
  const nearestCooldown = boards
    .filter((b) => b.status === 'free' && b.cooldownUntil)
    .map((b) => b.cooldownUntil!)
    .sort()[0];
  const freeCount = boards.filter((b) => b.status === 'free' && !b.cooldownUntil).length;

  const filters: TabOption<Filter>[] = [
    { value: 'all', label: 'Все', count: loading ? undefined : boards.length },
    { value: 'free', label: 'Доступные', count: loading ? undefined : freeCount },
  ];
  // отключённые стенды видит только администратор
  const disabledCount = boards.filter((b) => b.status === 'disabled').length;
  if (admin && (disabledCount > 0 || filter === 'disabled')) {
    filters.push({ value: 'disabled', label: 'Отключённые', count: loading ? undefined : disabledCount });
  }

  // карточки появляются «волной»: у каждой следующей небольшая задержка (не больше 0,36 с)
  const card = (board: Board, index: number) => (
    <li key={board.id} className="animate-rise-in" style={{ animationDelay: `${Math.min(index, 12) * 30}ms` }}>
      <BoardCard
        board={board}
        mine={board.id === session?.boardId}
        switching={session !== null && board.id !== session.boardId}
        starting={startingId === board.id}
        onStart={start}
        showFamily={mixed}
      />
    </li>
  );

  return (
    <>
      {/* телефон: заголовок и «⋯» в одной строке, вкладки — на всю ширину ниже; с sm — всё в одну строку */}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-5">
        <h1 className="mr-auto text-[44px] font-bold leading-none tracking-[-0.04em] sm:text-[52px]">Стенды</h1>
        <div data-tour="filter" className="order-3 w-full rounded-full sm:order-2 sm:w-auto">
          <SegmentedTabs label="Фильтр стендов" options={filters} value={filter} onChange={setFilter} className="w-full" />
        </div>
        {admin && (
          <div className="order-2 sm:order-3">
            <BoardsBulkMenu />
          </div>
        )}
      </div>
      {mixed && (
        <SegmentedTabs
          label="Тип платы"
          options={[{ value: ALL_FAMILIES, label: 'Все платы' }, ...families.map((f) => ({ value: f, label: f }))]}
          value={shownFamily}
          onChange={setFamily}
          className="mt-4 w-full sm:w-fit"
        />
      )}
      {!loading && <Tour id="boards" user={user?.login ?? ''} steps={BOARDS_TOUR} />}

      {error ? (
        <EmptyState
          className="mt-8"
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
      ) : shown.length > 0 ? (
        <ul className={cn(grid, 'mt-6 sm:mt-8')}>{shown.map(card)}</ul>
      ) : (
        <EmptyState
          className="mt-8"
          icon={<Cpu className="size-6" />}
          title={
            !boards.length
              ? 'Стенды отсутствуют'
              : filter === 'disabled'
                ? 'Отключённые стенды отсутствуют'
                : 'Доступные стенды отсутствуют'
          }
          description={
            !boards.length ? (
              admin ? (
                'Добавьте стенд через меню рядом с фильтром: укажите код платы и адрес агента.'
              ) : undefined
            ) : filter === 'disabled' ? undefined : nearest ? (
              <>
                Ближайший стенд освободится в <span className="font-semibold tabular-nums text-ink">{nearest}</span>. Чтобы
                получить уведомление, нажмите на колокольчик на карточке стенда.
              </>
            ) : nearestCooldown ? (
              <>
                Повторное подключение к стенду возможно с{' '}
                <span className="font-semibold tabular-nums text-ink">{nearestCooldown}</span>.
              </>
            ) : (
              'Стенды временно недоступны. Повторите попытку позже.'
            )
          }
          action={
            boards.length ? (
              <Button
                variant="outline"
                onClick={() => {
                  setFilter('all');
                  setFamily(ALL_FAMILIES);
                }}
              >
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
