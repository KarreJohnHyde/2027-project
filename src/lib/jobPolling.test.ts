import assert from "node:assert/strict"
import { test } from "node:test"
import {
  JobContactLostError,
  pollUntilTerminal,
  retryTransient,
  type PollableJob,
} from "./jobPolling.ts"

class Transient extends Error {}
const isTransient = (error: unknown) => error instanceof Transient
const noSleep = async () => {}
const job = (status: string): PollableJob => ({ id: 7, status, message: null })

test("a transient poll failure does not abandon a job that later succeeds", async () => {
  const replies: Array<PollableJob | Error> = [
    job("RUNNING"),
    new Transient(),
    new Transient(),
    job("SUCCEEDED"),
  ]
  const updates: Array<string | null> = []
  const final = await pollUntilTerminal(
    job("QUEUED"),
    async () => {
      const next = replies.shift()!
      if (next instanceof Error) throw next
      return next
    },
    {
      isTransient,
      sleep: noSleep,
      onUpdate: (update) => updates.push(update.message),
    },
  )
  assert.equal(final.status, "SUCCEEDED")
  assert.ok(
    updates.some((message) => message?.startsWith("Reconnecting")),
    "reconnection is shown to the user",
  )
})

test("persistent loss of contact names the job instead of reporting a generic outage", async () => {
  await assert.rejects(
    pollUntilTerminal(
      job("RUNNING"),
      async () => {
        throw new Transient()
      },
      { isTransient, sleep: noSleep, maxTransientFailures: 3 },
    ),
    (error: unknown) =>
      error instanceof JobContactLostError &&
      error.jobId === 7 &&
      error.lastStatus === "RUNNING" &&
      /do not start a new run/.test(error.message),
  )
})

test("a non-transient error (for example 401 or 404) is raised at once", async () => {
  let calls = 0
  await assert.rejects(
    pollUntilTerminal(
      job("RUNNING"),
      async () => {
        calls += 1
        throw new Error("not found")
      },
      { isTransient, sleep: noSleep },
    ),
    /not found/,
  )
  assert.equal(calls, 1)
})

test("the consecutive-failure budget resets after a successful poll", async () => {
  const replies: Array<PollableJob | Error> = [
    new Transient(),
    new Transient(),
    job("RUNNING"),
    new Transient(),
    new Transient(),
    job("FAILED"),
  ]
  const final = await pollUntilTerminal(
    job("RUNNING"),
    async () => {
      const next = replies.shift()!
      if (next instanceof Error) throw next
      return next
    },
    { isTransient, sleep: noSleep, maxTransientFailures: 2 },
  )
  assert.equal(final.status, "FAILED")
})

test("retryTransient re-reads a stored result and stops after its attempt budget", async () => {
  let calls = 0
  assert.equal(
    await retryTransient(
      async () => {
        calls += 1
        if (calls < 3) throw new Transient()
        return "run"
      },
      { isTransient, sleep: noSleep },
    ),
    "run",
  )
  calls = 0
  await assert.rejects(
    retryTransient(
      async () => {
        calls += 1
        throw new Transient()
      },
      { isTransient, sleep: noSleep, attempts: 2 },
    ),
  )
  assert.equal(calls, 2)
})
