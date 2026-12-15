import { describe, expect, it } from 'vitest';
import { AUTH_KEY, EMPTY_AUTH, REMEMBER_DAYS, loadAuth, saveAuth, type Storages } from './authStorage';
import type { User } from '../api/types';

function memoryStore() {
  const map = new Map<string, string>();
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
    removeItem: (k: string) => void map.delete(k),
    has: (k: string) => map.has(k),
  };
}

function storages() {
  const s = { session: memoryStore(), local: memoryStore() };
  return s as Storages & typeof s;
}

const user: User = { login: 'ddk29', name: 'Иванов И. И.', initials: 'ИИ', role: 'student', fullName: 'Иванов И. И.' };
const DAY = 24 * 60 * 60 * 1000;
const T0 = 1_800_000_000_000;

describe('authStorage', () => {
  it('без «Запомнить меня» хранит вход только до закрытия браузера', () => {
    const st = storages();
    saveAuth({ user, session: null, remember: false }, T0, st);
    expect(st.session.has(AUTH_KEY)).toBe(true);
    expect(st.local.has(AUTH_KEY)).toBe(false);
    expect(loadAuth(T0, st).user).toEqual(user);
  });

  it('с «Запомнить меня» хранит вход 30 дней, потом забывает', () => {
    const st = storages();
    saveAuth({ user, session: null, remember: true }, T0, st);
    expect(st.local.has(AUTH_KEY)).toBe(true);
    expect(st.session.has(AUTH_KEY)).toBe(false);

    // «закрыли браузер»: sessionStorage пуст, localStorage остался
    expect(loadAuth(T0 + (REMEMBER_DAYS - 1) * DAY, st)).toMatchObject({ user, remember: true });
    expect(loadAuth(T0 + REMEMBER_DAYS * DAY + 1, st)).toEqual(EMPTY_AUTH);
    expect(st.local.has(AUTH_KEY)).toBe(false);
  });

  it('выход стирает вход из обоих хранилищ', () => {
    const st = storages();
    saveAuth({ user, session: null, remember: true }, T0, st);
    saveAuth(EMPTY_AUTH, T0, st);
    expect(st.local.has(AUTH_KEY)).toBe(false);
    expect(st.session.has(AUTH_KEY)).toBe(false);
  });

  it('смена режима не оставляет старую запись', () => {
    const st = storages();
    saveAuth({ user, session: null, remember: true }, T0, st);
    saveAuth({ user, session: null, remember: false }, T0, st);
    expect(st.local.has(AUTH_KEY)).toBe(false);
    expect(st.session.has(AUTH_KEY)).toBe(true);
  });

  it('истёкший сеанс с платой не восстанавливается, а вход — да', () => {
    const st = storages();
    const session = { boardId: '03', endsAt: T0 + 5000, expiresAt: T0 + 1000, idleWarningAt: null };
    saveAuth({ user, session, remember: true }, T0, st);
    expect(loadAuth(T0 + 500, st).session).toEqual(session);
    expect(loadAuth(T0 + 2000, st)).toMatchObject({ user, session: null });
  });

  it('битые данные не ломают приложение', () => {
    const st = storages();
    st.local.setItem(AUTH_KEY, '{не json');
    expect(loadAuth(T0, st)).toEqual(EMPTY_AUTH);
  });
});
