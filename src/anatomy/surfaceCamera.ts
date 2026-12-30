/** Clip distances use the same millimetre frame as the native surface vertices. */
export function surfaceCamera(focusSize: number, extent: [number, number, number]) {
  const diagonal = Math.hypot(...extent);
  const span = focusSize > 0 ? focusSize : diagonal || 1;
  const distance = 2.6 * span;
  const position: [number, number, number] = [0, -0.35 * distance, distance];
  // The target can lie at one end of a fragmented mask. At the zoom limit,
  // allow a full bounding-box diagonal behind it as well as the eye distance.
  const maxDistance = Math.hypot(...position) + 5 * diagonal;
  return { position, near: span / 1000, far: maxDistance + Math.max(diagonal, span), maxDistance };
}
