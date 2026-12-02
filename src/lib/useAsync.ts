import { useCallback, useEffect, useState, type DependencyList } from "react";
import { errorMessage } from "./format";
import { startAsyncTask } from "./asyncTask";

export type AsyncState<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
};

/** Runs an async loader when its dependencies change; stale responses are discarded. */
export function useAsync<T>(loader: (signal: AbortSignal) => Promise<T> | null, deps: DependencyList): AsyncState<T> {
  const [settled, setSettled] = useState<{ run: typeof loader; nonce: number; data: T | null; error: string | null } | null>(null);
  const [nonce, setNonce] = useState(0);
  const run = useCallback(loader, deps); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    return startAsyncTask(run,
      (data) => setSettled({ run, nonce, data, error: null }),
      (error: unknown) => setSettled({ run, nonce, data: null, error: errorMessage(error) }),
    );
  }, [run, nonce]);

  const reload = useCallback(() => setNonce((value) => value + 1), []);
  // A changed case/source hides prior data immediately, before passive effect
  // cleanup. Refreshing the same loader may retain its data while it reloads.
  const sameInput = settled?.run === run;
  const loading = !sameInput || settled.nonce !== nonce;
  return { data: sameInput ? settled.data : null, error: !loading ? settled?.error ?? null : null, loading, reload };
}
