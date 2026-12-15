import { TpuLogo } from '../ui/Logo';
import { BoardIllustration } from '../ui/BoardIllustration';

export function LoginHero() {
  return (
    <section className="relative flex flex-col overflow-hidden bg-[radial-gradient(70%_55%_at_85%_15%,#2a6b3a_0%,var(--color-forest)_45%,var(--color-night)_100%)] p-6 text-white sm:p-14">
      <div className="flex items-center gap-3">
        <TpuLogo pill />
      </div>

      {/* Иллюстрация — только на широких экранах */}
      <div className="flex items-center justify-center py-8 max-lg:hidden 2xl:py-12">
        <div className="relative w-full max-w-[480px] 2xl:max-w-[540px]">
          {/*
            Без поворота: тонкие линии SVG под углом ложились на пиксельную сетку лесенкой.
            Глубину даёт подложка со сдвигом. Без backdrop-blur: он рисовал белую рамку при ресайзе.
          */}
          <div aria-hidden className="absolute inset-0 translate-x-5 translate-y-5 rounded-card border border-white/[0.06] bg-white/[0.03]" />
          <div
            aria-hidden
            className="relative rounded-card border border-white/10 bg-[#141614] p-8 shadow-[0_40px_80px_-24px_rgb(0_0_0/0.7)]"
          >
            <BoardIllustration active leds className="w-full" />
          </div>
        </div>
      </div>

      <div className="mt-8 lg:mt-0">
        <h1 className="text-[56px] font-extrabold leading-[0.92] tracking-[-0.04em] sm:text-[72px] 2xl:text-[88px]">
          Board
          <br />
          <span className="text-brand-light">Cast</span>
        </h1>
        <p className="mt-4 text-lg font-semibold text-white sm:text-[22px]">Удалённая лаборатория ПЛИС</p>
      </div>
    </section>
  );
}
