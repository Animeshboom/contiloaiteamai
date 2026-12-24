import { CalendarDays, CheckCircle2, Clapperboard, CalendarOff, Users, XCircle } from "lucide-react"

import { BannerArt } from "@/components/project-banner"
import { SkylineArt } from "@/components/reports/art"
import { formatDate } from "@/lib/format"
import type { Project, ReportMetrics } from "@/lib/types"

/** The day at a glance over the project's own picture (or the studio backdrop). */
export function ReportBanner({ project, day, team, metrics }: {
  project?: Project; day: string; team: string; metrics?: ReportMetrics
}) {
  const t = metrics?.totals
  const facts = [
    ["Total artists", t?.team_members, "#4f8a4d", Users], ["Present", t?.present, "#3f9d57", CheckCircle2],
    ["On leave", t?.on_leave, "#c9791c", CalendarOff], ["Absent", t?.absent, "#c92c45", XCircle],
  ] as const
  const inner = (
    <div className="relative flex min-h-28 flex-col justify-center gap-3 bg-gradient-to-r from-[#22060d]/90 via-[#22060d]/25 to-[#22060d]/70 px-4 py-3 text-white lg:flex-row lg:items-center lg:justify-between lg:px-6">
      <div className="flex min-w-0 items-center gap-4">
        <span className="hidden size-14 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-[#f2a93b] to-[#c4321f] shadow-lg sm:grid"><Clapperboard className="size-8" /></span>
        <div className="min-w-0">
          <h2 className="text-xl font-extrabold tracking-tight text-balance drop-shadow sm:text-2xl">{project ? `${project.code} — ${project.title}` : "All projects"}</h2>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-white/90">
            <span className="inline-flex items-center gap-1.5"><CalendarDays className="size-3.5" />{day ? formatDate(day, true) : "—"}</span>
            <span className="inline-flex items-center gap-1.5 border-l border-white/30 pl-3"><Users className="size-3.5" />{team}</span>
            {metrics?.as_of && <span className="text-white/70">as of {metrics.as_of}</span>}
            {!!t?.not_checked_in && <span className="text-[#ffd98a]">{t.not_checked_in} not checked in</span>}
          </p>
        </div>
      </div>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {facts.map(([label, value, color, Icon]) => (
          <div key={label} className="flex min-w-24 flex-col items-center rounded-xl border border-white/15 bg-[#1d050b]/70 px-3 py-2 backdrop-blur-sm">
            <dd className="flex items-center gap-2 text-xl font-bold tabular leading-none">
              <span className="grid size-6 place-items-center rounded-full" style={{ background: color }}><Icon className="size-3.5" /></span>{value ?? "—"}
            </dd>
            <dt className="mt-1.5 whitespace-nowrap text-[11px] text-white/85">{label}</dt>
          </div>
        ))}
      </dl>
    </div>
  )
  return project?.banner_version
    ? <BannerArt projectId={project.id} version={project.banner_version} className="mb-3 overflow-hidden rounded-xl">{inner}</BannerArt>
    : <div className="relative mb-3 overflow-hidden rounded-xl"><SkylineArt />{inner}</div>
}
