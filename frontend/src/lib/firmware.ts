export const FIRMWARE_EXT = '.sof';
export const FIRMWARE_MAX_MB = 50;

/** Проверяет файл прошивки. Возвращает текст ошибки или null, если файл подходит. */
export function validateFirmware(file: { name: string; size: number }): string | null {
  const dot = file.name.lastIndexOf('.');
  const ext = dot >= 0 ? file.name.slice(dot).toLowerCase() : '';
  if (ext !== FIRMWARE_EXT) return `Недопустимый формат файла. Требуется файл ${FIRMWARE_EXT}.`;
  if (file.size === 0) return 'Файл не содержит данных.';
  if (file.size > FIRMWARE_MAX_MB * 1024 * 1024) return `Размер файла превышает ${FIRMWARE_MAX_MB} МБ.`;
  return null;
}
