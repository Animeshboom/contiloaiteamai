import type { Scene, WorkStatus } from "./types"

export type SceneSort = "number" | "title" | "duration" | "status"
export interface SceneView { query: string; status: WorkStatus | "all"; sort: SceneSort }

const ORDER: WorkStatus[] = ["not_started", "in_progress", "in_review", "approved", "completed"]
const done = (s: Scene) => s.status === "approved" || s.status === "completed"

export function viewScenes(scenes: Scene[], view: SceneView, people?: Map<number, Set<string>>): Scene[] {
  const q = view.query.trim().toLowerCase()
  const found = scenes.filter((s) =>
    (view.status === "all" || s.status === view.status) &&
    (!q || [s.label, s.title, s.description, ...(s.characters ?? []), ...(people?.get(s.id) ?? [])]
      .some((text) => text?.toLowerCase().includes(q))))
  return found.sort((a, b) => {
    const byNumber = a.scene_number - b.scene_number
    if (view.sort === "title") return (a.title ?? "").localeCompare(b.title ?? "") || byNumber
    if (view.sort === "duration") return (b.duration_sec ?? 0) - (a.duration_sec ?? 0) || byNumber
    if (view.sort === "status") return ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || byNumber
    return byNumber
  })
}

export function episodeStats(scenes: Scene[]) {
  const sum = (list: Scene[]) => list.reduce((n, s) => n + (s.duration_sec || 0), 0)
  const total = sum(scenes)
  const approvedSec = sum(scenes.filter(done))
  const approved = scenes.filter(done).length
  const inProgress = scenes.filter((s) => s.status === "in_progress" || s.status === "in_review").length
  return {
    total, approvedSec, percent: total > 0 ? Math.round((approvedSec / total) * 100) : 0,
    approved, inProgress, pending: scenes.length - approved - inProgress,
  }
}

/** The scene's Drive (or first reference) link, only if it is an ordinary web address. */
export function driveLink(scene: Scene): string | undefined {
  const links = (scene.reference_links ?? []).filter((l) => /^https?:\/\//i.test(l.url ?? ""))
  return (links.find((l) => l.url.includes("drive.google.com") || l.label?.toLowerCase().includes("drive")) ?? links[0])?.url
}
