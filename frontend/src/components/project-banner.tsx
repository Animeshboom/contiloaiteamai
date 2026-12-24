import { useState, type ReactNode } from "react"
import { ImagePlus, Lock } from "lucide-react"

import { BannerDialog } from "@/components/banner-dialog"
import { ProjectStatusBadge } from "@/components/common"
import { Skeleton } from "@/components/ui/misc"
import { formatDate, titleCase } from "@/lib/format"
import { usePrivateImage } from "@/lib/images"
import type { ProjectDetail } from "@/lib/types"
import { cn } from "@/lib/utils"

/** The picture itself (or the studio gradient), with whatever is laid over it. */
export function BannerArt({ projectId, version, className, children }: {
  projectId: number; version: string | null | undefined; className?: string; children?: ReactNode
}) {
  const image = usePrivateImage(`/projects/${projectId}/banner`, version)
  return (
    <div className={cn("st-banner relative isolate overflow-hidden", className)}>
      {image.url && <img src={image.url} alt="" className="st-fade absolute inset-0 -z-10 size-full object-cover" />}
      {image.loading && <Skeleton className="absolute inset-0 -z-10 rounded-none opacity-40" />}
      {children}
    </div>
  )
}

/** Cinematic header of a project: banner, title, status and the facts about it. */
export function ProjectHero({ project: p, actions }: { project: ProjectDetail; actions?: ReactNode }) {
  const [editingBanner, setEditingBanner] = useState(false)
  const facts = [
    ["Type", titleCase(p.project_type ?? "")], ["Team", p.team_name ?? "—"], ["Start", formatDate(p.start_date)],
    ["Expected completion", formatDate(p.expected_completion_date)],
    ["Scope", `${p.episode_count} episode${p.episode_count === 1 ? "" : "s"}, ${p.scene_count} scene${p.scene_count === 1 ? "" : "s"}`],
  ]
  return (
    <section className="mb-6 overflow-hidden rounded-xl border bg-card">
      <BannerArt projectId={p.id} version={p.banner_version} className="flex min-h-52 flex-col justify-between gap-6 p-4 sm:aspect-[3.4/1] sm:p-6">
        <div className="flex justify-end">
          {p.can_manage && (
            <button type="button" onClick={() => setEditingBanner(true)}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-md bg-black/55 px-3 py-1.5 text-xs font-medium text-white backdrop-blur transition-colors hover:bg-black/75 focus-visible:outline-2 focus-visible:outline-white">
              <ImagePlus className="size-3.5" />{p.banner_version ? "Change banner" : "Add banner"}
            </button>
          )}
        </div>
        <div className="text-white [text-shadow:0_1px_8px_rgb(0_0_0/0.7)]">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="font-mono font-medium">{p.code}</span>
            <span className="rounded-full bg-card [text-shadow:none]"><ProjectStatusBadge status={p.status} /></span>
            {!p.can_manage && <span className="inline-flex items-center gap-1 text-white/80"><Lock className="size-3" />View only</span>}
          </div>
          <h2 className="mt-1.5 text-2xl font-bold tracking-tight text-balance sm:text-4xl">{p.title}</h2>
          {p.description && <p className="mt-1 line-clamp-2 max-w-2xl text-sm text-white/85">{p.description}</p>}
        </div>
      </BannerArt>
      <div className="flex flex-col gap-4 border-t p-4 lg:flex-row lg:items-center lg:justify-between">
        <dl className="grid grid-cols-2 gap-x-8 gap-y-3 text-sm sm:flex sm:flex-wrap">
          {facts.map(([k, v]) => (
            <div key={k}><dt className="text-xs text-muted-foreground">{k}</dt><dd className="mt-0.5 font-medium">{v}</dd></div>
          ))}
        </dl>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {editingBanner && <BannerDialog projectId={p.id} hasBanner={!!p.banner_version} onClose={() => setEditingBanner(false)} />}
    </section>
  )
}

export function WorkspaceSkeleton() {
  return (
    <div aria-label="Loading" className="space-y-4">
      <Skeleton className="h-64 w-full rounded-xl" />
      {[0, 1, 2].map((i) => <Skeleton key={i} className="h-24 w-full rounded-xl" />)}
    </div>
  )
}
