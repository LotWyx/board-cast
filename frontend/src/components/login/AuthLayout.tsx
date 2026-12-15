import { Navigate, Outlet } from 'react-router-dom';
import { LoginHero } from './LoginHero';
import { PageBackground } from '../layout/PageBackground';
import { useSession } from '../../session/SessionProvider';

/** Каркас экранов входа: тёмный блок с иллюстрацией + форма. Вошедших отправляет к платам. */
export function AuthLayout() {
  const { user } = useSession();

  if (user) return <Navigate to="/boards" replace />;

  return (
    <PageBackground>
      {/* Две панели одной высоты: тёмная с иллюстрацией и белая с формой — без пустого поля вокруг формы */}
      <main className="mx-auto grid min-h-dvh max-w-[1600px] gap-3 p-3 sm:gap-6 sm:p-6 lg:grid-cols-[minmax(0,1fr)_minmax(440px,560px)] lg:items-stretch">
        <LoginHero />
        <section className="flex items-center justify-center rounded-card bg-white px-6 py-8 shadow-card sm:px-10 sm:py-12">
          <Outlet />
        </section>
      </main>
    </PageBackground>
  );
}
