export const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"]
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024

/** Early, friendly check; the server checks the content again. */
export function imageProblem(file: File): string | null {
  if (!IMAGE_TYPES.includes(file.type)) return "Choose a JPEG, PNG or WebP image."
  if (file.size > MAX_IMAGE_BYTES) return "The image is larger than 5 MB."
  return null
}

/** Some hosts refuse requests over about 4.5 MB, so a large photo is made smaller before it is sent. */
export async function fitForUpload(file: File, maxSide = 1024): Promise<File> {
  if (file.size <= 4 * 1024 * 1024) return file
  const bitmap = await createImageBitmap(file)
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement("canvas")
  canvas.width = Math.round(bitmap.width * scale)
  canvas.height = Math.round(bitmap.height * scale)
  const ctx = canvas.getContext("2d")
  if (!ctx) throw new Error("This browser couldn't prepare the image.")
  ctx.fillStyle = "#fff"
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  bitmap.close()
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/jpeg", 0.9))
  if (!blob) throw new Error("This browser couldn't prepare the image.")
  return new File([blob], "photo.jpg", { type: "image/jpeg" })
}
