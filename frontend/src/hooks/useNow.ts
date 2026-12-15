import { useEffect, useState } from 'react';

/** Текущее время, обновляется раз в intervalMs: для «работает 00:12:34» и «5 с назад» */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}
