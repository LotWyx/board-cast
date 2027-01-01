import { useId, useState } from 'react';
import { Plus } from 'lucide-react';
import { ApiError, api, type AdminBoard } from '../../api';
import { Button } from '../ui/Button';
import { Modal } from '../ui/Modal';
import { TextField } from '../ui/TextField';
import { CHIP_RE, chipFamily, DEFAULT_CHIP } from '../../lib/chips';

const CODE_RE = /^[A-Za-z0-9_.-]{1,64}$/;
export const URL_RE = /^https?:\/\/[^\s/:]+(:\d{1,5})?(\/\S*)?$/;

/** Следующий свободный код вида board-N */
function nextCode(codes: string[]): string {
  const used = new Set(codes);
  let n = 1;
  while (used.has(`board-${n}`)) n += 1;
  return `board-${n}`;
}

/** «482913» → «482 913» по мере ввода; лишнее отбрасывается */
function formatPairCode(value: string): string {
  const digits = value.replace(/\D/g, '').slice(0, 6);
  return digits.length > 3 ? `${digits.slice(0, 3)} ${digits.slice(3)}` : digits;
}

/**
 * Новый стенд: код платы, адрес агента и код привязки, который агент показывает на компьютере
 * стенда. Сервер передаёт агенту ключ: стенд — в базу, ключ — в hosts.json; файлы править не нужно.
 */
export function AddBoardDialog({
  codes,
  onClose,
  onAdded,
}: {
  /** уже занятые коды — чтобы предложить свободный */
  codes: string[];
  onClose: () => void;
  onAdded: (board: AdminBoard) => void;
}) {
  const titleId = useId();
  const [code, setCode] = useState(() => nextCode(codes));
  const [url, setUrl] = useState('http://');
  const [pairCode, setPairCode] = useState('');
  const [chip, setChip] = useState(DEFAULT_CHIP);
  const [touched, setTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const codeOk = CODE_RE.test(code.trim());
  const urlOk = URL_RE.test(url.trim());
  const pairOk = pairCode.replace(/\D/g, '').length === 6;
  const chipValue = chip.trim().toUpperCase();
  const chipOk = CHIP_RE.test(chipValue);
  const family = chipFamily(chipValue);

  const save = async () => {
    setTouched(true);
    if (!codeOk || !urlOk || !pairOk || !chipOk) return;
    setSaving(true);
    setError(null);
    try {
      onAdded(await api.admin.addBoard(code.trim(), url.trim(), pairCode.replace(/\D/g, ''), chipValue));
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
          <Plus className="size-6" />
        </span>
        <h2 id={titleId} className="text-[22px] font-bold leading-7 tracking-[-0.01em] sm:text-2xl">
          Новый стенд
        </h2>
        <p className="mt-2.5 text-[15px] leading-6 text-muted">
          Запустите агент на компьютере стенда — он покажет код привязки и адрес. Если к компьютеру подключено
          несколько плат, у каждой свой адрес (например, …:9000/2) и код: они на вкладке стенда на странице агента.
        </p>
        <div className="mt-6 flex flex-col gap-4">
          <TextField
            label="Код платы"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            maxLength={64}
            autoComplete="off"
            spellCheck={false}
            error={touched && !codeOk ? 'Латиница, цифры, точка, дефис, подчёркивание' : undefined}
          />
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
          <TextField
            label="Код привязки"
            value={pairCode}
            onChange={(e) => setPairCode(formatPairCode(e.target.value))}
            placeholder="000 000"
            inputMode="numeric"
            autoComplete="one-time-code"
            error={touched && !pairOk ? 'Шесть цифр с экрана стенда' : undefined}
          />
          <div>
            <TextField
              label="Модель ПЛИС"
              value={chip}
              onChange={(e) => setChip(e.target.value.toUpperCase())}
              placeholder={DEFAULT_CHIP}
              maxLength={32}
              autoComplete="off"
              spellCheck={false}
              error={touched && !chipOk ? 'Маркировка чипа из Quartus, например EP3C25F324C8' : undefined}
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
            {saving ? 'Привязываем…' : 'Добавить'}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
