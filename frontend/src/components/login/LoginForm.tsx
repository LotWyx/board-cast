import { useState, type FormEvent } from 'react';
import { Loader2 } from 'lucide-react';
import { TextField } from '../ui/TextField';
import { Checkbox } from '../ui/Checkbox';
import { Button } from '../ui/Button';
import { api, ApiError, type User } from '../../api';

interface LoginFormProps {
  onSuccess: (user: User, remember: boolean) => void;
}

/** Вход по логину и паролю (самостоятельной регистрации нет) */
export function LoginForm({ onSuccess }: LoginFormProps) {
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | undefined>();
  const [pending, setPending] = useState(false);
  // по умолчанию выключено: студенты часто входят с общих компьютеров в аудиториях
  const [remember, setRemember] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(undefined);
    setPending(true);
    try {
      onSuccess(await api.login(login.trim(), password, remember), remember);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Сервер недоступен, попробуйте позже');
      setPending(false);
    }
  };

  return (
    <div className="w-full max-w-[440px]">
      <h2 className="text-[34px] font-bold leading-tight tracking-[-0.02em] sm:text-[40px]">Вход</h2>

      <form onSubmit={handleSubmit} noValidate className="mt-6 flex flex-col gap-5">
        <TextField
          label="Логин"
          name="login"
          placeholder="Введите логин"
          autoComplete="username"
          value={login}
          onChange={(e) => {
            setLogin(e.target.value);
            setError(undefined);
          }}
          invalid={Boolean(error)}
          disabled={pending}
        />
        <TextField
          label="Пароль"
          name="password"
          placeholder="Введите пароль"
          type="password"
          revealable
          capsLockHint
          autoComplete="current-password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            setError(undefined);
          }}
          error={error}
          disabled={pending}
        />

        <Checkbox
          name="remember"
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
          className="mt-2"
        >
          {pending ? 'Входим…' : 'Войти'}
        </Button>
      </form>
    </div>
  );
}
