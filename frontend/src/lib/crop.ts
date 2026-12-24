/** Which part of a picture to keep. `posX` / `posY` (0–1) slide the crop, `zoom` (≥1) shrinks it. */
export function cropRect(width: number, height: number, aspect: number, zoom: number, posX: number, posY: number) {
  const base = Math.min(width, height * aspect)
  const w = Math.round(base / zoom)
  const h = Math.round(w / aspect)
  return { x: Math.round((width - w) * posX), y: Math.round((height - h) * posY), width: w, height: h }
}

/** The most zoom that still leaves `minWidth` pixels of the original. */
export function maxZoom(width: number, height: number, aspect: number, minWidth: number) {
  return Math.max(1, Math.min(width, height * aspect) / minWidth)
}
