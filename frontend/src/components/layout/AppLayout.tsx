import { useState } from 'react';
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useSession } from '../../session/SessionProvider';
import { SessionWatcher } from '../../session/SessionWatcher';
import { FlashProvider } from '../../session/FlashProvider';
import { SessionTitle } from '../../session/SessionTitle';
import { BoardsProvider, useBoards } from '../../hooks/useBoards';
import { ConfirmDialog } from '../ui/ConfirmDialog';
import { Navbar } from './Navbar';
import { PageBackground } from './PageBackground';

/** Каркас страниц после входа: навбар, наблюдатель сеанса, подтверждение выхода */
export function AppLayout() {
  const { user } = useSession();
  const location = useLocation();

  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;

  return (
    <BoardsProvider>
      <Shell />
    </BoardsProvider>
  );
}

function Shell() {
  const { user, session, signOut } = useSession();
  const { boards } = useBoards();
  const navigate = useNavigate();
  const [confirmLogout, setConfirmLogout] = useState(false);
  const { pathname } = useLocation();
  const sessionBoard = boards.find((b) => b.id === session?.boardId);
  const sessionName = sessionBoard?.name ?? `стенд ${session?.boardId}`;

  const logout = async () => {
    await signOut();
    setConfirmLogout(false);
    navigate('/login');
  };

  return (
    <FlashProvider boardId={session?.boardId ?? null}>
      <PageBackground>
        <SessionWatcher />
        <SessionTitle endsAt={session?.endsAt ?? null} totalSeconds={session?.totalSeconds} boardName={session ? (sessionBoard?.name ?? `Стенд ${session.boardId}`) : null} />
        <Navbar
          user={user!}
          session={session}
          sessionBoard={sessionBoard}
          onLogout={() => (session ? setConfirmLogout(true) : void logout())}
        />
        <main className="mx-auto max-w-[1440px] px-3 pb-12 pt-6 sm:px-6 sm:pt-10 lg:px-8">
          {/* при смене страницы содержимое мягко проявляется */}
          <div key={pathname} className="animate-page-in">
            <Outlet />
          </div>
        </main>

        <ConfirmDialog
          open={confirmLogout}
          title="Выйти из аккаунта?"
          description={`Сеанс со стендом ${sessionName.replace(/^Стенд\s*/i, '')} будет завершён. Плата станет доступна другим пользователям.`}
          confirmLabel="Выйти"
          onCancel={() => setConfirmLogout(false)}
          onConfirm={logout}
        />
      </PageBackground>
    </FlashProvider>
  );
}
