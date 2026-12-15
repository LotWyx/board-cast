import { httpApi } from './http';
import { mockApi } from './mock';
import type { BoardCastApi } from './types';

/**
 * Единая точка доступа к бэкенду. По умолчанию — настоящий сервер (http.ts).
 * VITE_API=mock — работа без бэкенда на моках (см. сценарии ?demo=… в mock.ts).
 */
export const api: BoardCastApi = import.meta.env.VITE_API === 'mock' ? mockApi : httpApi;

export * from './types';
