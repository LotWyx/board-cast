import { useLocation, useNavigate } from 'react-router-dom';
import { LoginForm } from '../components/login/LoginForm';
import { useSession } from '../session/SessionProvider';

export function LoginPage() {
  const { signIn } = useSession();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? '/boards';

  return (
    <LoginForm
      onSuccess={(user, remember) => {
        signIn(user, remember);
        navigate(from, { replace: true });
      }}
    />
  );
}
