/**
 * Examinations in date order. Two on the same date keep the order in which they were entered (lower id first), so the
 * default comparison pair does not depend on the order in which the database returned them. Matches the backend.
 */
export function chronologicalExaminations<T extends {
  id: number
  exam_date: string
},>(examinations: readonly T[]): T[] {
  return [...examinations].sort(
    (left, right) =>
      left.exam_date.localeCompare(right.exam_date) || left.id - right.id,
  )
}
