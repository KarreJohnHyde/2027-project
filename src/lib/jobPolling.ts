/**
 * Polling a durable server job without abandoning it on a transient failure (QA F02).
 *
 * A completed head-CT series job was once shown as "server unreachable" although the job had SUCCEEDED and its run
 * was stored: a single failed status poll ended the wait. Here a transient failure (no response, or a gateway
 * 502/503/504) is retried with backoff and reported as reconnecting; only persistent loss of contact is raised, as a
 * JobContactLostError naming the job so the page can re-attach to it instead of starting another inference.
 * Kept free of browser and Vite globals so it runs under `node --test`.
 */

export interface PollableJob {
  id: number
  status: string
  message: string | null
}

export class JobContactLostError extends Error {
  readonly jobId: number
  readonly lastStatus: string
  /** The last transient failure, kept for diagnostics. */
  readonly lastFailure: unknown

  constructor(jobId: number, lastStatus: string, lastFailure: unknown) {
    super(
      `Lost contact with the MedTwin server while job #${jobId} was ${lastStatus.toLowerCase()}. The job continues on the server and stores its result when it finishes. Check the job again to load that result; do not start a new run.`,
    )
    this.name = "JobContactLostError"
    this.jobId = jobId
    this.lastStatus = lastStatus
    this.lastFailure = lastFailure
  }
}

export interface PollOptions<J extends PollableJob> {
  isTransient: (error: unknown) => boolean
  onUpdate?: (job: J) => void
  intervalMs?: number
  maxTransientFailures?: number
  sleep?: (ms: number) => Promise<void>
}

const wait = (ms: number) =>
  new Promise<void>((resolve) => setTimeout(resolve, ms))

/** Polls until the job is no longer QUEUED or RUNNING and returns its terminal state. */
export async function pollUntilTerminal<J extends PollableJob>(
  initial: J,
  fetchJob: (id: number) => Promise<J>,
  options: PollOptions<J>,
): Promise<J> {
  const {
    isTransient,
    onUpdate,
    intervalMs = 1500,
    maxTransientFailures = 6,
    sleep = wait,
  } = options
  let current = initial
  let failures = 0
  while (current.status === "QUEUED" || current.status === "RUNNING") {
    onUpdate?.(
      failures === 0
        ? current
        : {
            ...current,
            message: `Reconnecting to the server (attempt ${failures} of ${maxTransientFailures})`,
          },
    )
    await sleep(intervalMs * Math.min(4, 1 + failures))
    try {
      current = await fetchJob(current.id)
      failures = 0
    } catch (error) {
      if (!isTransient(error)) throw error
      failures += 1
      if (failures > maxTransientFailures)
        throw new JobContactLostError(current.id, current.status, error)
    }
  }
  onUpdate?.(current)
  return current
}

/** Runs an idempotent read again after a transient failure, up to `attempts` times in total. */
export async function retryTransient<T>(
  action: () => Promise<T>,
  options: {
    isTransient: (error: unknown) => boolean
    attempts?: number
    delayMs?: number
    sleep?: (ms: number) => Promise<void>
  },
): Promise<T> {
  const { isTransient, attempts = 4, delayMs = 1500, sleep = wait } = options
  for (let attempt = 1; ; attempt += 1) {
    try {
      return await action()
    } catch (error) {
      if (!isTransient(error) || attempt >= attempts) throw error
      await sleep(delayMs * attempt)
    }
  }
}
