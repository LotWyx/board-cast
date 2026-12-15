import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, type Account, type Role } from '../../api';
import { ago, clock, ROLE_LABEL } from '../../lib/admin';
import { cn } from '../../lib/cn';
import { SegmentedTabs, type TabOption } from '../boards/SegmentedTabs';
import { Pill } from '../ui/Pill';
import { SearchField } from '../ui/SearchField';
import { useToast } from '../ui/Toast';

type RoleFilter = Role | 'all';
const th = 'whitespace-nowrap px-4 py-3 text-left text-sm font-semibold text-muted';
const td = 'px-4 py-3 align-middle';

/**
 * Аккаунты — только просмотр: кто вошёл, кто за каким стендом, когда был последний вход.
 * Аккаунты ТПУ заводят на сервере (manage.py create-user); на сайте их не создают и не меняют.
 */
export function AccountsAdmin() {
  const toast = useToast();
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [roleFilter, setRoleFilter] = useState<RoleFilter>('student');
  const [query, setQuery] = useState('');

  const load = useCallback(async () => {
    try {
      setAccounts(await api.admin.accounts());
    } catch {
      toast({ tone: 'error', title: 'Не удалось загрузить аккаунты' });
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (accounts ?? []).filter(
      (a) =>
        (roleFilter === 'all' || a.role === roleFilter) &&
        (!needle || [a.fullName, a.login].some((s) => s.toLowerCase().includes(needle))),
    );
  }, [accounts, roleFilter, query]);

  const count = (role: Role) => accounts?.filter((a) => a.role === role).length;
  const tabs: TabOption<RoleFilter>[] = [
    { value: 'student', label: 'Студенты', count: count('student') },
    { value: 'admin', label: 'Администраторы', count: count('admin') },
    { value: 'all', label: 'Все', count: accounts?.length },
  ];

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:flex-wrap lg:items-center">
        <SegmentedTabs label="Роль" options={tabs} value={roleFilter} onChange={setRoleFilter} />
        <SearchField value={query} onChange={setQuery} placeholder="ФИО или логин" />
      </div>

      {!accounts ? (
        <div aria-busy className="h-64 animate-pulse rounded-panel bg-surface" />
      ) : visible.length === 0 ? (
        <p className="py-10 text-center text-base text-muted">Никого не найдено</p>
      ) : (
        <div className="overflow-x-auto rounded-panel border border-ink/10">
          <table className="w-full border-collapse text-[15px]">
            <thead className="bg-surface">
              <tr>
                <th scope="col" className={th}>Пользователь</th>
                <th scope="col" className={th}>Роль</th>
                <th scope="col" className={th}>Состояние</th>
                <th scope="col" className={th}>Последний вход</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((a) => (
                <tr key={a.id} className={cn('border-t border-ink/[0.07]', !a.active && 'text-muted')}>
                  <td className={td}>
                    <span className="block font-semibold">{a.fullName || '—'}</span>
                    <span className="font-mono text-sm text-muted">{a.login}</span>
                  </td>
                  <td className={cn(td, 'whitespace-nowrap')}>{ROLE_LABEL[a.role]}</td>
                  <td className={td}>
                    {!a.active ? (
                      <Pill tone="danger">Заблокирован</Pill>
                    ) : a.boardCode ? (
                      <Pill tone="ink">За стендом {a.boardCode}</Pill>
                    ) : a.signedIn ? (
                      <Pill tone="brand">Вошёл</Pill>
                    ) : (
                      <Pill tone="muted">Не в системе</Pill>
                    )}
                  </td>
                  <td className={cn(td, 'whitespace-nowrap')} title={a.lastLoginAt ? clock(a.lastLoginAt) : undefined}>
                    {a.lastLoginAt ? ago(a.lastLoginAt) : 'ни разу'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
