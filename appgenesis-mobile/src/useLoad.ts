import { useCallback, useEffect, useRef, useState } from 'react';

type Loaded<T> = { data: T | null; error: string; source: (() => Promise<T>) | null };

/** Carrega ao abrir e quando `load` muda. Uma resposta atrasada nunca substitui a mais recente. */
export function useLoad<T>(load: () => Promise<T>) {
  const [state, setState] = useState<Loaded<T>>({ data: null, error: '', source: null });
  const [reloading, setReloading] = useState(false);
  const latest = useRef(0);

  const run = useCallback(() => {
    const turn = ++latest.current;
    const finish = (next: (current: Loaded<T>) => Loaded<T>) => {
      if (turn !== latest.current) return;
      setState(next);
      setReloading(false);
    };
    return load().then(
      (data) => finish(() => ({ data, error: '', source: load })),
      (reason: unknown) => {
        const error = reason instanceof Error ? reason.message : 'Não foi possível carregar.';
        finish((current) => ({ data: current.data, error, source: load }));
      },
    );
  }, [load]);

  useEffect(() => {
    void run();
    return () => {
      latest.current += 1;
    };
  }, [run]);

  const reload = useCallback(() => {
    setReloading(true);
    return run();
  }, [run]);

  const loading = reloading || state.source !== load;
  return { data: state.data, error: loading ? '' : state.error, loading, reload };
}
