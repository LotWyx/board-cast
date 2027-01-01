import { useId, useState } from 'react';
import { Pencil } from 'lucide-react';
import { ApiError, api, type AdminBoard } from '../../api';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import { TextField } from '../ui/TextField';
import { CHIP_RE, chipFamily } from '../../lib/chips';
import { URL_RE } from './AddBoardDialog';

/**
 * Исправить данные стенда: модель ПЛИС (по ней выбирается программатор) и адрес агента
 * (например, у компьютера стенда сменился IP). Код платы не меняется: он связывает стенд с ключом.
 */
export function EditBoardDialog({
  board,
  onClose,
  onSaved,
}: {
  board: AdminBoard;
  onClose: () => void;
  onSaved: (board: AdminBoard) => void;
}) {
  const titleId = useId();
  const [url, setUrl] = useState(board.agentUrl ?? 'http://');
  const [chip, setChip] = useState(board.chip);
  const [touched, setTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const urlValue = url.trim().replace(/\/+$/, '');
  const urlOk = URL_RE.test(urlValue);
  const chipValue = chip.trim().toUpperCase();
  const chipOk = CHIP_RE.test(chipValue);
  const family = chipFamily(chipValue);
  const urlChanged = urlValue !== (board.agentUrl ?? '').replace(/\/+$/, '');
  const chipChanged = chipValue !== board.chip;

  const save = async () => {
    setTouched(true);
    if (!urlOk || !chipOk) return;
    if (!urlChanged && !chipChanged) {
      onClose();
      return;
    }
    setSaving(true);
    setError(null);
    try {
      onSaved(
        await api.admin.updateBoard(board.id, {
          url: urlChanged ? urlValue : undefined,
          chip: chipChanged ? chipValue : undefined,
        }),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Сервер не ответил. Попробуйте ещё раз.');
      setSaving(false);
    }
  };

  return (
    <Modal
      open
      onClose={saving ? () => {} : onClose}
      labelledBy={titleId}
      className="w-[calc(100%-24px)] max-w-[480px] max-sm:mt-auto max-sm:mb-3"
    >
      <form
        className="rounded-card bg-white p-6 shadow-pop sm:p-7"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          if (!saving) void save();
        }}
      >
        <span
          aria-hidden
          className="mb-5 inline-flex size-12 items-center justify-center rounded-[14px] bg-[radial-gradient(100%_100%_at_0%_0%,#245c33,var(--color-night))] text-brand-light"
        >
          <Pencil className="size-6" />
        </span>
        <h2 id={titleId} className="text-[22px] font-bold leading-7 tracking-[-0.01em] sm:text-2xl">
          Стенд {board.uiId}
        </h2>
        <p className="mt-2.5 text-[15px] leading-6 text-muted">
          Код платы {board.code} не меняется. Чтобы сменить его, удалите стенд и добавьте заново.
        </p>
        <div className="mt-6 flex flex-col gap-4">
          <div>
            <TextField
              label="Адрес агента"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="http://10.0.0.17:9000"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              error={touched && !urlOk ? 'Адрес вида http://10.0.0.17:9000 (второй стенд компьютера — …:9000/2)' : undefined}
            />
            {!(touched && !urlOk) && (
              <p className="mt-2 text-sm text-muted">Тот же агент по новому адресу — например, если сменился IP.</p>
            )}
          </div>
          <div>
            <TextField
              label="Модель ПЛИС"
              value={chip}
              onChange={(e) => setChip(e.target.value.toUpperCase())}
              maxLength={32}
              autoComplete="off"
              spellCheck={false}
              error={touched && !chipOk ? 'Маркировка чипа из Quartus, например EP3C25F324C6' : undefined}
            />
            {!(touched && !chipOk) && (
              <p className="mt-2 text-sm text-muted">
                {family ? `${family}. ` : chipOk ? 'Семейство не распознано. ' : ''}Как в Quartus: Assignments → Device.
              </p>
            )}
          </div>
        </div>
        {error && (
          <p role="alert" className="mt-4 rounded-panel bg-danger-soft px-4 py-3 text-sm font-medium text-danger">
            {error}
          </p>
        )}
        <div className="mt-7 grid grid-cols-2 gap-3">
          <Button type="button" variant="outline" onClick={onClose} disabled={saving}>
            Отмена
          </Button>
          <Button type="submit" disabled={saving}>
            {saving ? 'Сохраняем…' : 'Сохранить'}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
