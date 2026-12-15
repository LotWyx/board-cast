/**
 * Вход по почте ТПУ. На сервере хранится часть адреса до @ (login), домен всегда @tpu.ru;
 * ввести можно почту целиком (ivanov@tpu.ru) или только начало (ivanov).
 */
export const EMAIL_DOMAIN = 'tpu.ru';

/** login с сервера → почта для показа: ivanov → ivanov@tpu.ru */
export function toEmail(login: string): string {
  return login.includes('@') ? login : `${login}@${EMAIL_DOMAIN}`;
}
