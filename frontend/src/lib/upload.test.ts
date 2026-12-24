import { afterEach, describe, expect, it, vi } from "vitest"

import { fitForUpload } from "./upload"

afterEach(() => vi.restoreAllMocks())

describe("fitForUpload", () => {
  it("sends a small photo as it is", async () => {
    const file = new File(["x"], "a.png", { type: "image/png" })
    expect(await fitForUpload(file)).toBe(file)
  })
  it("shrinks a photo that is too big for the host's request limit", async () => {
    vi.stubGlobal("createImageBitmap", async () => ({ width: 4000, height: 3000, close() {} }))
    const size: number[] = []
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ fillRect() {}, drawImage() {} } as never)
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(function (this: HTMLCanvasElement, done) {
      size.push(this.width, this.height)
      done(new Blob(["small"], { type: "image/jpeg" }))
    })
    const big = new File([new Uint8Array(4.6 * 1024 * 1024)], "a.png", { type: "image/png" })
    const out = await fitForUpload(big)
    expect([out.type, out.size < big.size, ...size]).toEqual(["image/jpeg", true, 1024, 768])
  })
})
