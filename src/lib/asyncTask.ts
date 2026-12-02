/** One effect-owned task: synchronous throws and async failures share a handler. */
export function startAsyncTask<T>(
  load: (signal: AbortSignal) => Promise<T> | null,
  resolve: (value: T | null) => void,
  reject: (error: unknown) => void,
): () => void {
  const controller = new AbortController();
  let active = true;
  void Promise.resolve().then(() => active ? load(controller.signal) : null).then(
    (value) => { if (active) resolve(value); },
    (error: unknown) => { if (active) reject(error); },
  );
  return () => { active = false; controller.abort(); };
}
