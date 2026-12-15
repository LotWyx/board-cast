import type { FirmwareRef, FlashResult, LogLine } from '../api/types';

export type FlashStatus = 'idle' | 'uploading' | 'ready' | 'flashing' | 'success' | 'error';

export interface FlashState {
  status: FlashStatus;
  firmware: FirmwareRef | null;
  progress: number;
  lines: LogLine[];
}

export type FlashAction =
  | { type: 'upload' }
  | { type: 'uploadFailed' }
  | { type: 'select'; firmware: FirmwareRef }
  | { type: 'clear' }
  /** Сеанс сменился или завершён — сброс без условий */
  | { type: 'reset' }
  | { type: 'start' }
  | { type: 'line'; line: LogLine; progress: number }
  | { type: 'done'; result: FlashResult };

export const initialFlashState: FlashState = { status: 'idle', firmware: null, progress: 0, lines: [] };

/** Машина состояний прошивки (макет «Прошивка», экраны 01–04) */
export function flashReducer(state: FlashState, action: FlashAction): FlashState {
  const busy = state.status === 'flashing' || state.status === 'uploading';

  switch (action.type) {
    case 'upload':
      return busy ? state : { ...state, status: 'uploading' };

    case 'uploadFailed':
      return state.status === 'uploading' ? { ...state, status: state.firmware ? 'ready' : 'idle' } : state;

    case 'select':
      // файл нельзя сменить во время прошивки
      if (state.status === 'flashing') return state;
      return { status: 'ready', firmware: action.firmware, progress: 0, lines: [] };

    case 'clear':
      return busy ? state : initialFlashState;

    case 'reset':
      return initialFlashState;

    case 'start':
      if (!state.firmware || busy) return state;
      return { ...state, status: 'flashing', progress: 0, lines: [] };

    case 'line':
      if (state.status !== 'flashing') return state;
      return {
        ...state,
        lines: [...state.lines, action.line],
        progress: Math.max(state.progress, Math.min(100, action.progress)),
      };

    case 'done':
      if (state.status !== 'flashing') return state;
      return { ...state, status: action.result, progress: action.result === 'success' ? 100 : state.progress };
  }
}
