import assert from "node:assert/strict"
import { test } from "node:test"
import { chronologicalExaminations } from "./examinationOrder.ts"

const exam = (id: number, exam_date: string) => ({ id, exam_date })

test("examinations on the same date keep the order in which they were entered", () => {
  // The API can return a same-date pair in either order; the earlier-entered one (lower id) must come first.
  const ordered = chronologicalExaminations([
    exam(2, "2025-01-01T09:00:00"),
    exam(1, "2025-01-01T09:00:00"),
    exam(3, "2025-03-01T09:00:00"),
  ])
  assert.deepEqual(
    ordered.map((item) => item.id),
    [1, 2, 3],
  )
})

test("the date decides before the id", () => {
  const ordered = chronologicalExaminations([
    exam(1, "2025-03-01T09:00:00"),
    exam(2, "2024-12-01T09:00:00"),
  ])
  assert.deepEqual(
    ordered.map((item) => item.id),
    [2, 1],
  )
})

test("the input list is left unchanged", () => {
  const input = [exam(2, "2025-01-01T09:00:00"), exam(1, "2025-01-01T09:00:00")]
  chronologicalExaminations(input)
  assert.deepEqual(
    input.map((item) => item.id),
    [2, 1],
  )
})
