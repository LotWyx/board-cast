import { TpuLogo } from '../ui/Logo';
import { StatusBadge } from '../ui/StatusBadge';
import { BoardIllustration } from '../ui/BoardIllustration';

export function LoginHero() {
  return (
    <section className="relative flex flex-col overflow-hidden rounded-card bg-[radial-gradient(70%_55%_at_85%_15%,#2a6b3a_0%,var(--color-forest)_45%,var(--color-night)_100%)] p-6 text-white sm:p-10 lg:min-h-[640px] lg:p-12">
      <div className="flex items-center justify-between gap-3">
        <TpuLogo pill />
        {/* на телефоне иллюстрации нет — значок «В эфире» к ней и относится */}
        <StatusBadge kind="live" className="gap-2.5 px-5 py-3 text-base max-lg:hidden" />
      </div>

      {/* Иллюстрация — только на широких экранах; занимает всё свободное место и стоит по центру между логотипом и заголовком */}
      <div className="flex flex-1 items-center justify-center py-12 max-lg:hidden">
        <div className="relative w-full max-w-[520px]">
          {/* Без backdrop-blur: размытие под повёрнутым слоем при изменении размера окна
              рисовало белую рамку по краям его прямоугольника */}
          <div
            aria-hidden
            className="-rotate-2 rounded-card border border-white/10 bg-[#141614] p-10 shadow-[0_40px_80px_-24px_rgb(0_0_0/0.7)]"
          >
            <BoardIllustration active leds className="w-full" />
          </div>
        </div>
      </div>

      <div className="mt-8 lg:mt-0">
        <h1 className="text-[56px] font-extrabold leading-[0.92] tracking-[-0.04em] sm:text-[72px] lg:text-[88px]">
          Board
          <br />
          <span className="text-brand-light">Cast</span>
        </h1>
        <p className="mt-4 text-lg font-semibold text-white sm:text-xl">Удалённая лаборатория ПЛИС</p>
      </div>
    </section>
  );
}
