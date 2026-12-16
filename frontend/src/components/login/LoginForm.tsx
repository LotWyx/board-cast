import { useState, type FormEvent } from 'react';
import { Loader2 } from 'lucide-react';
import { TextField } from '../ui/TextField';
import { Checkbox } from '../ui/Checkbox';
import { Button } from '../ui/Button';
import { api, ApiError, type User } from '../../api';

interface LoginFormProps {
  onSuccess: (user: User, remember: boolean) => void;
}

const EMAIL_LABEL = 'Адрес электронной почты';
const PASSWORD_LABEL = 'Пароль';

/** Вход по почте ТПУ и паролю (самостоятельной регистрации нет). Почту можно без @tpu.ru */
export function LoginForm({ onSuccess }: LoginFormProps) {
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | undefined>();
  // ошибки заполнения — под своим полем; error — ответ сервера (под паролем)
  const [loginError, setLoginError] = useState<string | undefined>();
  const [passwordError, setPasswordError] = useState<string | undefined>();
  const [pending, setPending] = useState(false);
  // по умолчанию выключено: студенты часто входят с общих компьютеров в аудиториях
  const [remember, setRemember] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(undefined);
    const wrongEmail = login.trim() ? null : 'Введите адрес электронной почты';
    const wrongPassword = password ? null : 'Введите пароль';
    setLoginError(wrongEmail ?? undefined);
    setPasswordError(wrongPassword ?? undefined);
    if (wrongEmail || wrongPassword) return;
    setPending(true);
    try {
      onSuccess(await api.login(login.trim(), password, remember), remember);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Сервер недоступен. Попробуйте позже.');
      setPending(false);
    }
  };

  return (
    <div className="w-full max-w-[480px]">
      <h2 className="text-[36px] font-bold leading-tight tracking-[-0.02em] sm:text-[48px]">Авторизация</h2>

      <form onSubmit={handleSubmit} noValidate className="mt-8 flex flex-col gap-6">
        <TextField
          label={EMAIL_LABEL}
          name="login"
          variant="line"
          placeholder="Введите адрес электронной почты"
          autoComplete="username"
          inputMode="email"
          autoCapitalize="none"
          spellCheck={false}
          value={login}
          onChange={(e) => {
            setLogin(e.target.value);
            setError(undefined);
            setLoginError(undefined);
          }}
          error={loginError}
          invalid={Boolean(error)}
          disabled={pending}
        />
        <TextField
          label={PASSWORD_LABEL}
          name="password"
          variant="line"
          placeholder="Введите пароль"
          type="password"
          revealable
          capsLockHint
          autoComplete="current-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            setPasswordError(undefined);
            setError(undefined);
          }}
          error={passwordError ?? error}
          disabled={pending}
        />

        <Checkbox
          name="remember"
          variant="line"
          label="Запомнить меня"
          checked={remember}
          onChange={(e) => setRemember(e.target.checked)}
          disabled={pending}
          className="-mt-1"
        />

        <Button
          type="submit"
          size="lg"
          fullWidth
          disabled={pending}
          leftIcon={pending ? <Loader2 className="size-5 animate-spin" /> : undefined}
          // главная кнопка страницы — градиент заметнее, чем у обычных зелёных кнопок
          className="mt-2 min-h-16 bg-[linear-gradient(135deg,#5ee38a_0%,#2fc653_45%,#1a9435_100%)] text-lg font-bold text-ink"
        >
          {pending ? 'Входим…' : 'Вход'}
        </Button>
      </form>
    </div>
  );
}
