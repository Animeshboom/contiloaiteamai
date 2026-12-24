import { ChevronDown, Clock, Eye, FileText, FolderOpen, Pencil, Plus, Trash2, UserPlus } from "lucide-react"
import { useState } from "react"

import { WorkStatusBadge } from "@/components/common"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/form-controls"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { formatDuration, titleCase } from "@/lib/format"
import { driveLink, episodeStats } from "@/lib/scenes"
import type { Episode, Scene } from "@/lib/types"
import { cn } from "@/lib/utils"

export interface EpisodeCardProps {
  episode: Episode
  visible: Scene[]  // after search, filter and sort
  open: boolean
  onToggle: () => void
  manage: boolean
  canAssign: boolean
  picked: number[]
  onPick: (ids: number[]) => void
  onAssign: (sceneIds: number[]) => void
  people: Map<number, Set<string>>
  peopleStatus: string
  onEdit: () => void
  onDelete: () => void
  onImport: () => void
  onAddScene: () => void
  onBulk: () => void
  onView: (s: Scene) => void
  onEditScene: (s: Scene) => void
  onDeleteScene: (s: Scene) => void
}

const SEGMENT = (s: Scene) =>
  s.status === "approved" || s.status === "completed" ? "bg-success"
    : s.status === "in_review" ? "bg-warning" : s.status === "in_progress" ? "bg-info" : "bg-muted-foreground/25"

/** One block per scene, as wide as the scene is long: the episode's running order at a glance. */
function RuntimeStrip({ scenes, percent }: { scenes: Scene[]; percent: number }) {
  return (
    <div role="progressbar" aria-label="Approved runtime" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}
      className="st-grow flex h-2 gap-px overflow-hidden rounded-sm">
      {[...scenes].sort((a, b) => a.scene_number - b.scene_number).map((s) => (
        <span key={s.id} title={`${s.label}: ${titleCase(s.status)}`} className={cn("min-w-0.5", SEGMENT(s))}
          style={{ flexGrow: s.duration_sec || 30, flexBasis: 0 }} />
      ))}
    </div>
  )
}

export function EpisodeCard(props: EpisodeCardProps) {
  const { episode: ep, visible, open, manage, canAssign, picked, people } = props
  // Closed episodes are not built until first opened; after that they stay, so closing can animate.
  const [mounted, setMounted] = useState(open)
  if (open && !mounted) setMounted(true)
  const stats = episodeStats(ep.scenes)
  const allIds = ep.scenes.map((s) => s.id)
  const shownIds = visible.map((s) => s.id)
  const pickedHere = allIds.filter((id) => picked.includes(id))
  const pickedHidden = pickedHere.filter((id) => !shownIds.includes(id)).length
  const number = String(ep.episode_number).padStart(2, "0")
  const panel = `episode-${ep.id}-scenes`

  return (
    <Card className={cn("overflow-hidden transition-[border-color,box-shadow] duration-200 hover:border-primary/40", open && "shadow-lg")}>
      <div className="flex flex-wrap items-start gap-3 p-3 sm:p-4">
        <button type="button" onClick={props.onToggle} aria-expanded={open} aria-controls={panel}
          className="flex min-w-0 flex-1 basis-64 cursor-pointer items-center gap-3 text-left">
          <span className="grid size-12 shrink-0 place-items-center rounded-lg bg-primary/10 font-mono text-sm font-semibold text-primary">
            EP{number}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-base font-semibold">{ep.title}</span>
            <span className="mt-0.5 flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
              <span>{visible.length === ep.scenes.length
                ? `${ep.scenes.length} scene${ep.scenes.length === 1 ? "" : "s"}`
                : `${visible.length} of ${ep.scenes.length} scenes`}</span>
              <span className="inline-flex items-center gap-1 font-mono"><Clock className="size-3" />{formatDuration(stats.total)}</span>
              <span>{stats.percent}% approved</span>
            </span>
          </span>
          <ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform duration-200", !open && "-rotate-90")} />
        </button>
        <div className="flex items-center gap-1">
          <WorkStatusBadge status={ep.status} />
          {manage && (
            <>
              <Button variant="outline" size="sm" className="ml-1 h-8 gap-1.5 text-xs" onClick={props.onImport}>
                <FileText className="size-3.5 text-primary" />Import Screenplay
              </Button>
              <Button variant="ghost" size="icon" className="size-8" onClick={props.onEdit} aria-label={`Edit episode ${ep.episode_number}`}>
                <Pencil className="size-3.5" />
              </Button>
              <Button variant="ghost" size="icon" className="size-8 text-muted-foreground hover:text-destructive"
                onClick={props.onDelete} aria-label={`Delete episode ${ep.episode_number}`}>
                <Trash2 className="size-3.5" />
              </Button>
            </>
          )}
        </div>
      </div>

      {ep.scenes.length > 0 && (
        <div className="px-3 pb-3 sm:px-4">
          <RuntimeStrip scenes={ep.scenes} percent={stats.percent} />
          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-x-4 text-xs text-muted-foreground">
            <span><span className="font-mono font-medium text-success">{formatDuration(stats.approvedSec)}</span> of{" "}
              <span className="font-mono">{formatDuration(stats.total || 1320)}</span> approved</span>
            <span className="flex gap-3">
              <span>{stats.approved} approved</span><span>{stats.inProgress} in progress</span><span>{stats.pending} pending</span>
            </span>
          </div>
        </div>
      )}

      <div id={panel} className={cn("st-collapse", open && "is-open")} inert={!open}>
        <div className="min-h-0 overflow-hidden">
          {mounted && (
            <div className="@container border-t px-2 pb-3">
              {ep.description && <p className="px-2 pt-3 text-xs text-muted-foreground">{ep.description}</p>}
              {canAssign && ep.scenes.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 px-2 pt-3">
                  <span className="text-xs text-muted-foreground">
                    {pickedHidden ? `${pickedHidden} ticked scene${pickedHidden === 1 ? " is" : "s are"} hidden by the search or filter.` : "Tick scenes to give them to artists."}
                  </span>
                  <Button size="sm" disabled={pickedHere.length === 0} onClick={() => props.onAssign(pickedHere)}>
                    <UserPlus className="size-3.5" />
                    {pickedHere.length === 0 ? "Assign scenes" : `Assign ${pickedHere.length} scene${pickedHere.length === 1 ? "" : "s"}`}
                  </Button>
                </div>
              )}
              {visible.length > 0 ? (
                <Table className="mt-2 @max-4xl:block">
                  <TableHeader className="@max-4xl:block">
                    <TableRow className="@max-4xl:flex @max-4xl:items-center @max-4xl:border-0">
                      {canAssign && (
                        <TableHead className="w-8 @max-4xl:flex @max-4xl:items-center @max-4xl:gap-2 @max-4xl:px-2">
                          <Checkbox aria-label={`Select all scenes of episode ${ep.episode_number}`}
                            checked={shownIds.every((id) => picked.includes(id))}
                            onCheckedChange={(c) => props.onPick([...picked.filter((id) => !shownIds.includes(id)), ...(c ? shownIds : [])])} />
                          <span className="@4xl:hidden">Select all</span>
                        </TableHead>
                      )}
                      <TableHead className="w-16 @max-4xl:hidden">Scene</TableHead>
                      <TableHead className="@max-4xl:hidden">Title and cast</TableHead>
                      <TableHead className="w-24 @max-4xl:hidden">Duration</TableHead>
                      {manage && <TableHead className="@max-4xl:hidden">Assigned to</TableHead>}
                      <TableHead className="w-20 @max-4xl:hidden">Drive</TableHead>
                      <TableHead className="w-24 @max-4xl:hidden">Status</TableHead>
                      <TableHead className="w-24 text-right @max-4xl:hidden">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody className="@max-4xl:block">
                    {visible.map((s) => <SceneRow key={s.id} scene={s} {...props} names={people.get(s.id)} />)}
                  </TableBody>
                </Table>
              ) : (
                <p className="py-6 text-center text-xs text-muted-foreground">
                  {ep.scenes.length === 0
                    ? "No scenes in this episode yet. Import a shooting script or add scenes manually."
                    : "No scenes here match the search or filter."}
                </p>
              )}
              {manage && (
                <div className="flex flex-wrap items-center gap-2 px-2 pt-3">
                  <Button variant="outline" size="sm" onClick={props.onAddScene}><Plus className="size-3.5" />Add scene</Button>
                  <Button variant="ghost" size="sm" onClick={props.onBulk}>Add multiple…</Button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </Card>
  )
}

/** A table row on wide screens; a compact block on phones. */
function SceneRow({ scene: s, names, manage, canAssign, picked, onPick, peopleStatus, onView, onEditScene, onDeleteScene }:
  EpisodeCardProps & { scene: Scene; names?: Set<string> }) {
  const link = driveLink(s)
  const cast = s.characters ?? []
  return (
    <TableRow className="transition-colors hover:bg-muted/40 @max-4xl:flex @max-4xl:flex-wrap @max-4xl:items-center @max-4xl:gap-x-2 @max-4xl:py-2">
      {canAssign && (
        <TableCell className="@max-4xl:p-1">
          <Checkbox aria-label={`Select ${s.label}`} checked={picked.includes(s.id)}
            onCheckedChange={(c) => onPick(c ? [...picked, s.id] : picked.filter((id) => id !== s.id))} />
        </TableCell>
      )}
      <TableCell className="font-mono text-xs font-semibold text-primary @max-4xl:p-1">{s.label}</TableCell>
      <TableCell className="@max-4xl:min-w-0 @max-4xl:basis-[calc(100%-6.5rem)] @max-4xl:p-1">
        <button type="button" className="cursor-pointer text-left font-medium hover:underline" onClick={() => onView(s)}>
          {s.title ?? "—"}
        </button>
        {s.description && <p className="mt-0.5 line-clamp-1 text-xs text-muted-foreground @max-4xl:hidden">{s.description}</p>}
        {cast.length > 0 && (
          <p className="mt-1 flex flex-wrap gap-1" aria-label="Cast">
            {cast.slice(0, 3).map((c) => <span key={c} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">{c}</span>)}
            {cast.length > 3 && <span className="text-[10px] text-muted-foreground">+{cast.length - 3}</span>}
          </p>
        )}
      </TableCell>
      <TableCell className={cn("font-mono text-xs text-muted-foreground @max-4xl:p-1", s.duration_sec == null && "@max-4xl:hidden")}>
        {s.duration_sec != null ? formatDuration(s.duration_sec) : "—"}
      </TableCell>
      {manage && (
        <TableCell className="text-xs @max-4xl:order-1 @max-4xl:basis-full @max-4xl:p-1">
          <span className="text-muted-foreground @4xl:hidden">Assigned to: </span>
          {names?.size ? [...names].join(", ") : <span className="text-muted-foreground">{peopleStatus}</span>}
        </TableCell>
      )}
      <TableCell className={cn("@max-4xl:p-1", !link && "@max-4xl:hidden")}>
        {link ? (
          <a href={link} target="_blank" rel="noopener noreferrer" title={link}
            className="inline-flex items-center gap-1 rounded bg-info/10 px-2 py-0.5 text-xs font-medium text-info hover:underline">
            <FolderOpen className="size-3" />Drive
          </a>
        ) : <span className="text-xs text-muted-foreground">—</span>}
      </TableCell>
      <TableCell className="@max-4xl:p-1"><WorkStatusBadge status={s.status} /></TableCell>
      <TableCell className="text-right @max-4xl:ml-auto @max-4xl:p-1">
        <div className="flex items-center justify-end gap-1">
          <Button variant="ghost" size="icon" className="size-7 @max-4xl:size-8" aria-label={`View ${s.label}`} title="View screenplay" onClick={() => onView(s)}>
            <Eye className="size-3.5" />
          </Button>
          {manage && (
            <>
              <Button variant="ghost" size="icon" className="size-7 @max-4xl:size-8" aria-label={`Edit ${s.label}`} title="Edit scene" onClick={() => onEditScene(s)}>
                <Pencil className="size-3.5" />
              </Button>
              <Button variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-destructive @max-4xl:size-8"
                aria-label={`Delete ${s.label}`} title="Delete scene" onClick={() => onDeleteScene(s)}>
                <Trash2 className="size-3.5" />
              </Button>
            </>
          )}
        </div>
      </TableCell>
    </TableRow>
  )
}
