import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeftRight } from 'lucide-react';
import { ApiError, type Board } from '../api';
import { useBoards } from '../hooks/useBoards';
import { useToast } from '../components/ui/Toast';
import { ConfirmDialog } from '../components/ui/ConfirmDialog';
import { useSession } from './SessionProvider';

/**
 * Подключиться к плате: при успехе — на страницу стенда, при гонке — экран «Стенд занят».
 * Если я уже работаю с другой платой, сначала спрашиваем: тот сеанс завершится.
 * `switchDialog` нужно отрисовать там, где используется хук.
 */
export function useStartSession() {
  const { session, startSession } = useSession();
  const { boards, reload } = useBoards();
  const toast = useToast();
  const navigate = useNavigate();
  const [startingId, setStartingId] = useState<string | null>(null);
  const [switchTo, setSwitchTo] = useState<Board | null>(null);

  const connect = async (board: Board) => {
    setStartingId(board.id);
    try {
      const { switchedFrom } = await startSession(board.id);
      await reload();
      navigate(`/boards/${board.id}`);
      window.scrollTo({ top: 0, behavior: 'smooth' });
      if (switchedFrom) toast({ tone: 'success', title: `Сеанс со стендом ${switchedFrom} завершён`, description: `Открыт сеанс со стендом ${board.id}.` });
    } catch (e) {
      await reload();
      if (e instanceof ApiError && e.code === 'board_taken') {
        toast({ tone: 'warn', title: e.message, description: board.mine ? undefined : 'Выберите другой доступный стенд.' });
        navigate(`/boards/${board.id}`);
      } else {
        toast({ tone: 'error', title: e instanceof ApiError ? e.message : 'Не удалось подключиться к плате. Повторите попытку.' });
      }
    } finally {
      setStartingId(null);
    }
  };

  const start = async (board: Board) => {
    if (session && session.boardId !== board.id) {
      setSwitchTo(board);
      return;
    }
    await connect(board);
  };

  const current = boards.find((b) => b.id === session?.boardId);
  const switchDialog = (
    <ConfirmDialog
      open={switchTo !== null}
      title={`Перейти на ${switchTo?.name.toLowerCase() ?? 'другой стенд'}?`}
      description={`Одновременно можно работать только с одной платой. Сеанс со стендом ${current?.id ?? session?.boardId} будет завершён, плата станет доступна другим пользователям.`}
      confirmLabel="Перейти"
      tone="primary"
      icon={<ArrowLeftRight className="size-6" />}
      onCancel={() => setSwitchTo(null)}
      onConfirm={async () => {
        const board = switchTo;
        setSwitchTo(null);
        if (board) await connect(board);
      }}
    />
  );

  return { start, startingId, switchDialog };
}
