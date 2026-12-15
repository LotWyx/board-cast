import { Navigate, useSearchParams } from 'react-router-dom';
import { VisitsAdmin } from '../components/admin/VisitsAdmin';
import { useSession } from '../session/SessionProvider';

/** /journal — журнал подключений к стендам. Только для администратора. */
export function JournalPage() {
  const { user } = useSession();
  // ?board=ID — переход «История подключений» из панели стенда
  const [params] = useSearchParams();
  const boardId = Number(params.get('board')) || undefined;
  if (!user) return null;
  if (user.role !== 'admin') return <Navigate to="/boards" replace />;

  return (
    <>
      <h1 className="text-[44px] font-bold leading-none tracking-[-0.04em] sm:text-[52px]">Журнал</h1>
      <div className="mt-6 sm:mt-8">
        <VisitsAdmin key={boardId} initialBoardId={boardId} />
      </div>
    </>
  );
}
