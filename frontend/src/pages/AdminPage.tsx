import { useState } from 'react';
import { Navigate } from 'react-router-dom';
import { AccountsAdmin } from '../components/admin/AccountsAdmin';
import { BoardsAdmin } from '../components/admin/BoardsAdmin';
import { LoginsAdmin } from '../components/admin/LoginsAdmin';
import { VisitsAdmin } from '../components/admin/VisitsAdmin';
import { SegmentedTabs, type TabOption } from '../components/boards/SegmentedTabs';
import { Card } from '../components/ui/Card';
import { useSession } from '../session/SessionProvider';

type Tab = 'boards' | 'visits' | 'logins' | 'accounts';

const tabs: TabOption<Tab>[] = [
  { value: 'boards', label: 'Стенды' },
  { value: 'visits', label: 'Подключения' },
  { value: 'logins', label: 'Входы' },
  { value: 'accounts', label: 'Аккаунты' },
];

/** /admin — платы, журнал подключений к платам, журнал входов на сайт, аккаунты. Только для роли admin. */
export function AdminPage() {
  const { user } = useSession();
  const [tab, setTab] = useState<Tab>('boards');
  if (!user) return null;
  if (user.role !== 'admin') return <Navigate to="/boards" replace />;

  return (
    <>
      <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-[40px] font-bold leading-none tracking-[-0.04em] sm:text-[52px]">Админ-панель</h1>
          <p className="mt-3 text-base text-muted">Платы лаборатории, кто и когда к ним подключался, входы на сайт</p>
        </div>
        <SegmentedTabs label="Разделы админ-панели" options={tabs} value={tab} onChange={setTab} />
      </div>
      {tab === 'boards' ? (
        <div className="mt-6 sm:mt-8">
          <BoardsAdmin />
        </div>
      ) : (
        <Card className="mt-6 sm:mt-8">
          {tab === 'visits' ? <VisitsAdmin /> : tab === 'logins' ? <LoginsAdmin /> : <AccountsAdmin />}
        </Card>
      )}
    </>
  );
}
