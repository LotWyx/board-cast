/**
 * Модели ПЛИС: маркировка чипа (как в Quartus, Assignments → Device) → семейство.
 * Тот же список, что у сервера (backend/app/chips.py); сервер сам отдаёт семейство платы,
 * здесь — для подсказки при добавлении стенда и для демо-режима.
 */

/** Чип стенда, если сервер его не прислал (Cyclone V GX Starter Kit) */
export const DEFAULT_CHIP = '5CGXFC5C6F27C7';

export const CHIP_RE = /^[A-Z0-9]{4,32}$/;

// длинные префиксы раньше коротких
const FAMILIES: [string, string][] = [
  ['EP4CGX', 'Cyclone IV GX'],
  ['EP4CE', 'Cyclone IV E'],
  ['EP3C', 'Cyclone III'],
  ['EP2C', 'Cyclone II'],
  ['EP1C', 'Cyclone'],
  ['10CL', 'Cyclone 10 LP'],
  ['10M', 'MAX 10'],
  ['5C', 'Cyclone V'],
  ['5M', 'MAX V'],
  ['EPM', 'MAX II'],
  ['5S', 'Stratix V'],
  ['EP4S', 'Stratix IV'],
  ['5A', 'Arria V'],
  ['EP2AGX', 'Arria II GX'],
];

/** «EP3C25F324C8» → «Cyclone III»; null — неизвестное семейство */
export function chipFamily(chip: string | null | undefined): string | null {
  const c = (chip ?? '').trim().toUpperCase();
  if (!c) return null;
  return FAMILIES.find(([prefix]) => c.startsWith(prefix))?.[1] ?? null;
}
