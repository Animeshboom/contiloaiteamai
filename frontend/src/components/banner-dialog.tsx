import { useEffect, useRef, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { Trash2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import { ConfirmDialog, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { api } from "@/lib/api"
import { cropRect, maxZoom } from "@/lib/crop"
import { useAction } from "@/lib/queries"
import { imageProblem } from "@/lib/upload"

const ASPECT = 3
const MIN_WIDTH = 960
const MIN_HEIGHT = 320

export function BannerDialog({ projectId, hasBanner, onClose }: { projectId: number; hasBanner: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const canvas = useRef<HTMLCanvasElement>(null)
  const drag = useRef<{ x: number; y: number } | null>(null)
  const [image, setImage] = useState<HTMLImageElement | null>(null)
  const [view, setView] = useState({ zoom: 1, x: 0.5, y: 0.5 })
  const [problem, setProblem] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)
  const after = {
    invalidate: [["project"], ["projects"]],
    onSuccess: () => { qc.removeQueries({ queryKey: ["private-image", `/projects/${projectId}/banner`] }); onClose() },
  }
  const upload = useAction((file: File) => api.upload(`/projects/${projectId}/banner`, file), { success: "Banner saved", ...after })
  const remove = useAction(() => api.del(`/projects/${projectId}/banner`), { success: "Banner removed", ...after })

  const choose = (file: File | undefined) => {
    if (!file) return
    const why = imageProblem(file)
    setProblem(why)
    setImage(null)
    if (why) return
    const url = URL.createObjectURL(file)
    const next = new Image()
    next.onload = () => {
      URL.revokeObjectURL(url)
      if (next.naturalWidth < MIN_WIDTH || next.naturalHeight < MIN_HEIGHT)
        return setProblem(`Use a picture of at least ${MIN_WIDTH} × ${MIN_HEIGHT} pixels.`)
      setView({ zoom: 1, x: 0.5, y: 0.5 })
      setImage(next)
    }
    next.onerror = () => { URL.revokeObjectURL(url); setProblem("This file couldn't be opened as an image.") }
    next.src = url
  }

  const rect = image && cropRect(image.naturalWidth, image.naturalHeight, ASPECT, view.zoom, view.x, view.y)

  const paint = (target: HTMLCanvasElement) => {
    const ctx = target.getContext("2d")
    if (!ctx || !image || !rect) return
    ctx.fillStyle = "#000"  // transparent areas of a PNG
    ctx.fillRect(0, 0, target.width, target.height)
    ctx.drawImage(image, rect.x, rect.y, rect.width, rect.height, 0, 0, target.width, target.height)
  }
  useEffect(() => { if (canvas.current) paint(canvas.current) })

  const save = () => {
    if (!rect) return
    const out = document.createElement("canvas")
    out.width = Math.max(MIN_WIDTH, Math.min(2400, rect.width))
    out.height = Math.round(out.width / ASPECT)
    paint(out)
    out.toBlob((blob) => {
      if (blob) upload.mutate(new File([blob], "banner.jpg", { type: "image/jpeg" }))
      else setProblem("This browser couldn't prepare the image.")
    }, "image/jpeg", 0.9)
  }

  const clamp = (n: number) => Math.min(1, Math.max(0, n))
  const move = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drag.current || !image || !rect) return
    const scale = rect.width / e.currentTarget.clientWidth
    const dx = (e.clientX - drag.current.x) * scale
    const dy = (e.clientY - drag.current.y) * scale
    drag.current = { x: e.clientX, y: e.clientY }
    setView((v) => ({
      ...v,
      x: clamp(v.x - dx / Math.max(1, image.naturalWidth - rect.width)),
      y: clamp(v.y - dy / Math.max(1, image.naturalHeight - rect.height)),
    }))
  }

  const slider = (label: string, key: "zoom" | "x" | "y", min: number, max: number) => (
    <label className="grid grid-cols-[6rem_1fr] items-center gap-2 text-xs text-muted-foreground">
      {label}
      <input type="range" min={min} max={max} step={0.01} value={view[key]} disabled={max <= min}
        onChange={(e) => setView({ ...view, [key]: Number(e.target.value) })} className="accent-primary" />
    </label>
  )

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent wide>
        <DialogHeader>
          <DialogTitle>Project banner</DialogTitle>
          <DialogDescription>A wide picture, JPEG, PNG or WebP, up to 5 MB and at least 960 × 320 pixels.</DialogDescription>
        </DialogHeader>
        <label className="grid gap-1 text-xs font-medium text-muted-foreground">
          Banner image
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => choose(e.target.files?.[0])}
            className="rounded-md border border-input p-2 text-sm text-foreground file:mr-3 file:cursor-pointer file:rounded file:border-0 file:bg-secondary file:px-3 file:py-1 file:text-secondary-foreground" />
        </label>
        {problem && <p role="alert" className="text-sm text-destructive">{problem}</p>}
        {image && (
          <div className="grid gap-3">
            <canvas ref={canvas} width={900} height={300} aria-label="Banner preview"
              className="aspect-[3/1] w-full cursor-grab touch-none rounded-lg border active:cursor-grabbing"
              onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY }; e.currentTarget.setPointerCapture(e.pointerId) }}
              onPointerMove={move} onPointerUp={() => { drag.current = null }} onPointerCancel={() => { drag.current = null }} />
            {slider("Zoom", "zoom", 1, maxZoom(image.naturalWidth, image.naturalHeight, ASPECT, MIN_WIDTH))}
            {slider("Left to right", "x", 0, 1)}
            {slider("Top to bottom", "y", 0, 1)}
          </div>
        )}
        <DialogFooter className="sm:justify-between">
          {hasBanner ? (
            <Button type="button" variant="ghost" className="text-destructive hover:text-destructive"
              onClick={() => setConfirming(true)}><Trash2 />Remove banner</Button>
          ) : <span />}
          <div className="flex flex-col-reverse gap-2 sm:flex-row">
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="button" disabled={!image} loading={upload.isPending} onClick={save}>Save banner</Button>
          </div>
        </DialogFooter>
        <ConfirmDialog open={confirming} onOpenChange={setConfirming} destructive title="Remove this banner?"
          description="The project goes back to the default background." confirmLabel="Remove" loading={remove.isPending}
          onConfirm={() => remove.mutate(undefined)} />
      </DialogContent>
    </Dialog>
  )
}
