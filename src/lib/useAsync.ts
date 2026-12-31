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
  const [input, setInput] = useState(() => ({ loader, deps: [...deps] }));
  const [settled, setSettled] = useState<{ input: typeof input; nonce: number; data: T | null; error: string | null } | null>(null);
  const [nonce, setNonce] = useState(0);
  // Match React's dependency comparison while keeping the effect's request identity explicit.
  if (deps.length !== input.deps.length || deps.some((value, index) => !Object.is(value, input.deps[index]))) {
    setInput({ loader, deps: [...deps] });
  }

  useEffect(() => {
    return startAsyncTask(input.loader,
      (data) => setSettled({ input, nonce, data, error: null }),
      (error: unknown) => setSettled({ input, nonce, data: null, error: errorMessage(error) }),
    );
  }, [input, nonce]);

  const reload = useCallback(() => setNonce((value) => value + 1), []);
  // A changed case/source hides prior data immediately, before passive effect
  // cleanup. Refreshing the same loader may retain its data while it reloads.
  const sameInput = settled?.input === input;
  const loading = !sameInput || settled.nonce !== nonce;
  return { data: sameInput ? settled.data : null, error: !loading ? settled?.error ?? null : null, loading, reload };
}
