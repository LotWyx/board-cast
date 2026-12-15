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
      {/*
        Одна карточка по центру экрана: тёмная часть с иллюстрацией и узкая колонка с формой.
        Высота — по содержимому, а не во весь экран: ничего не растягивается и форма не перетягивает внимание.
      */}
      <main className="relative isolate flex min-h-dvh items-center justify-center overflow-hidden p-3 sm:p-6">
        {/* Фон: спокойный градиент — светлая мята по диагонали, без узоров и пятен */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 -z-10 bg-[linear-gradient(135deg,#e4efe6_0%,#f3f4f3_42%,#f3f4f3_58%,#e6efe8_100%)]"
        />

        <div className="grid w-full max-w-[1360px] overflow-hidden rounded-[36px] bg-white shadow-pop lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)] xl:grid-cols-[minmax(0,1fr)_600px]">
          <LoginHero />
          <section className="flex items-center justify-center px-6 py-10 sm:px-14 sm:py-16">
            <Outlet />
          </section>
        </div>
      </main>
    </PageBackground>
  );
}
