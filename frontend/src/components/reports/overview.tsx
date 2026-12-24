import { useState } from "react"
import { Link } from "react-router-dom"
import { AlertOctagon, AlertTriangle, BarChart3, Clapperboard, ClipboardList, FileText, CheckCircle2, Hourglass, Info, Send, Users, XCircle } from "lucide-react"

import { AttendanceRoster } from "@/components/attendance-roster"
import { ArtistTable } from "@/components/reports/artist-table"
import { Button } from "@/components/ui/button"
import type { ReportMetrics } from "@/lib/types"
import { cn } from "@/lib/utils"

function Kpis({ m }: { m: ReportMetrics }) {
  const t = m.totals
  const cards = [
    ["Assigned", t.scenes_assigned, `${t.assignments_distributed} new assignment(s)`, ClipboardList, "--rp-blue"],
    ["Submitted", t.scenes_submitted, `${t.submissions} submission(s)`, Send, "--rp-green"],
    ["Approved", t.scenes_approved, t.approval_rate_pct != null ? `${t.approval_rate_pct}% of reviewed` : "No reviews yet", CheckCircle2, "--rp-amber"],
    ["Rejected", t.scenes_rejected, "Sent back for revision", XCircle, "--rp-red"],
    ["Pending review", t.pending_reviews, `${t.delayed_assignments} delayed · ${t.incomplete_assignments} incomplete`, Hourglass, "--rp-amber"],
  ] as const
  return (
    <div className="grid grid-cols-2 gap-2.5 md:grid-cols-5">
      {cards.map(([label, value, hint, Icon, tone]) => (
        <div key={label} className="rp-card rp-lift flex gap-2 p-2.5 last:max-md:col-span-2"
          style={{ background: `color-mix(in srgb, var(${tone}) 9%, var(--card))`, borderColor: `color-mix(in srgb, var(${tone}) 22%, var(--border))` }}>
          <Icon className="mt-0.5 size-5 shrink-0" style={{ color: `var(${tone})` }} />
          <div className="min-w-0">
            <div className="truncate text-xs font-semibold">{label}</div>
            <div className="text-2xl font-extrabold leading-tight tabular">{value}</div>
            <div className="text-[10px] leading-tight text-muted-foreground">{hint}</div>
          </div>
        </div>
      ))}
    </div>
  )
}

/** A ring of who is where. The legend carries every number, so colour is never the only clue. */
function Attendance({ m }: { m: ReportMetrics }) {
  const [full, setFull] = useState(false)
  const t = m.totals
  const parts = [
    ["Present", t.present, "var(--rp-green)"], ["On leave", t.on_leave, "var(--rp-blue)"], ["Absent", t.absent, "var(--rp-red)"],
    ["Not checked in", t.not_checked_in, "var(--rp-amber)"], ["Day off", t.day_off ?? 0, "var(--muted-foreground)"],
  ] as const
  let at = 0
  const pct = (n: number) => (t.team_members ? Math.round((n / t.team_members) * 100) : 0)
  return (
    <section className={cn("rp-card flex flex-col p-3", full && "md:col-span-2 lg:col-span-3")} aria-label="Attendance">
      <h3 className="rp-head mb-2"><Users />Today's attendance</h3>
      <div className="flex items-center gap-3">
        <svg viewBox="0 0 36 36" className="size-24 shrink-0 -rotate-90" role="img" aria-label={`${t.present} of ${t.team_members} present`}>
          <circle cx="18" cy="18" r="15" fill="none" stroke="var(--muted)" strokeWidth="4" />
          {parts.map(([label, n, color]) => {
            const share = t.team_members ? (n / t.team_members) * 94.25 : 0
            const start = at
            at += share
            return share > 0 && <circle key={label} cx="18" cy="18" r="15" fill="none" stroke={color} strokeWidth="4" strokeDasharray={`${Math.max(share - 0.6, 0.1)} 94.25`} strokeDashoffset={-start} />
          })}
          <g transform="rotate(90 18 18)" textAnchor="middle" fill="var(--foreground)">
            <text x="18" y="17.5" fontSize="7" fontWeight="800">{t.present} / {t.team_members}</text>
            <text x="18" y="23.5" fontSize="4">Present</text>
          </g>
        </svg>
        <ul className="min-w-0 flex-1 space-y-1.5 text-[11px]">
          {parts.filter(([, n], i) => n > 0 || i < 3).map(([label, n, color]) => (
            <li key={label} className="flex items-center gap-1.5"><span className="size-2 shrink-0 rounded-full" style={{ background: color }} /><span className="flex-1">{label}</span><span className="whitespace-nowrap font-semibold tabular">{n} <span className="font-normal text-muted-foreground">({pct(n)}%)</span></span></li>
          ))}
        </ul>
      </div>
      <Button variant="outline" size="sm" className="mt-auto h-7 self-end text-[11px]" aria-expanded={full} onClick={() => setFull(!full)}>{full ? "Hide details" : "View details"}</Button>
      {full && <div className="rp-in mt-3"><AttendanceRoster m={m} /></div>}
    </section>
  )
}

function Projects({ m, base }: { m: ReportMetrics; base: string }) {
  return (
    <section className="rp-card p-3" aria-label="Projects worked on">
      <h3 className="rp-head mb-2"><Clapperboard />Projects worked on</h3>
      {!m.projects.length ? <p className="py-6 text-center text-xs text-muted-foreground">No project activity on this day.</p> : (
        <div className="max-h-32 overflow-y-auto">
          <table className="w-full text-[11px]">
            <thead className="bg-muted/70 text-muted-foreground">
              <tr><th className="px-2 py-1.5 text-left font-semibold">Project</th>{["Active", "Subm.", "Appr.", "Rej."].map((h) => <th key={h} className="px-1.5 py-1.5 text-right font-semibold">{h}</th>)}</tr>
            </thead>
            <tbody>
              {m.projects.map((p) => {
                const name = <span className="block max-w-28 truncate 2xl:max-w-48" title={`${p.code} ${p.title}`}><span className="block font-mono font-semibold leading-tight text-primary">{p.code}</span>{p.title}</span>
                return (
                  <tr key={p.code} className="border-b last:border-0">
                    <td className="px-2 py-1">{p.project_id ? <Link to={`${base}/projects/${p.project_id}`} className="font-medium hover:underline">{name}</Link> : name}</td>
                    {[p.assignments_active, p.scenes_submitted, p.scenes_approved, p.scenes_rejected].map((v, i) => <td key={i} className="px-1.5 py-1 text-right tabular">{v}</td>)}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

/** Today's review outcome. Percentages are of reviewed scenes only, since approvals may be for earlier work. */
function Progress({ m }: { m: ReportMetrics }) {
  const t = m.totals
  const reviewed = t.scenes_approved + t.scenes_rejected
  const pct = (n: number) => (reviewed ? Math.round((n / reviewed) * 100) : 0)
  const rows = [
    ["Submitted today", String(t.scenes_submitted), "--rp-blue"], ["Approved", `${t.scenes_approved} (${pct(t.scenes_approved)}%)`, "--rp-green"],
    ["Rejected", `${t.scenes_rejected} (${pct(t.scenes_rejected)}%)`, "--rp-red"], ["Submissions pending review", String(t.pending_reviews), "--rp-amber"],
  ] as const
  return (
    <section className="rp-card p-3 md:col-span-2 lg:col-span-1" aria-label="Production progress">
      <h3 className="rp-head mb-2"><BarChart3 />Production progress</h3>
      <p className="mb-1.5 text-[11px] font-semibold">Scenes assigned today: {t.scenes_assigned}</p>
      <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-muted" role="img" aria-label={`${t.scenes_approved} approved and ${t.scenes_rejected} rejected of ${reviewed} reviewed`}>
        {reviewed > 0 && <><span style={{ width: `${pct(t.scenes_approved)}%`, background: "var(--rp-green)" }} /><span className="flex-1" style={{ background: "var(--rp-red)" }} /></>}
      </div>
      <ul className="mt-2.5 space-y-1.5 text-[11px]">
        {rows.map(([label, value, tone]) => (
          <li key={label} className="flex items-center gap-2"><span className="size-2 shrink-0 rounded-full" style={{ background: `var(${tone})` }} /><span className="flex-1">{label}</span><span className="font-semibold tabular">{value}</span></li>
        ))}
      </ul>
    </section>
  )
}

/** Observations read straight from the figures, each with somewhere to act on it. */
function Remarks({ m, base }: { m: ReportMetrics; base: string }) {
  const lead = base === "/lead"
  const t = m.totals
  type Item = { level: "high" | "medium" | "info"; text: string; to?: string; link?: string }
  const items: Item[] = [
    ...m.delayed_assignments.map((d): Item => ({ level: "high", text: `${d.artist}: “${d.title}” (${d.project}) is past its deadline, ${d.deadline}.`, to: lead ? "/lead/assignments" : undefined, link: "Assignments" })),
    ...m.artists.filter((a) => (a.attendance === "absent" || a.attendance === "leave") && a.active_assignments).map((a): Item => ({ level: "high", text: `${a.name} is ${a.attendance === "leave" ? "on leave" : "absent"} with ${a.active_assignments} open assignment(s).`, to: `${base}/${lead ? "artists" : "employees"}`, link: lead ? "Artists" : "Employees" })),
    ...(t.pending_reviews ? [{ level: "medium", text: `${t.pending_reviews} submission(s) awaiting review.`, to: lead ? "/lead/reviews" : undefined, link: "Reviews" } as Item] : []),
    ...(t.scenes_rejected ? [{ level: "medium", text: `${t.scenes_rejected} scene(s) were sent back for revision.`, to: lead ? "/lead/reviews" : undefined, link: "Reviews" } as Item] : []),
    ...(t.late_submissions ? [{ level: "info", text: `${t.late_submissions} submission(s) arrived after their deadline.` } as Item] : []),
    ...m.artists.filter((a) => a.work_note).map((a): Item => ({ level: "info", text: `${a.name}’s note: ${a.work_note}` })),
  ]
  const style = { high: [AlertOctagon, "--rp-red", "Urgent"], medium: [AlertTriangle, "--rp-amber", "Watch"], info: [Info, "--rp-blue", "Note"] } as const
  return (
    <section className="rp-card flex min-h-0 flex-col p-3" aria-label="Remarks and highlights">
      <h3 className="rp-head" title="Read from the records, not written by AI."><FileText />Remarks &amp; highlights</h3>
      {!items.length && <p className="py-6 text-center text-xs text-muted-foreground">Nothing needs attention on this day.</p>}
      <ul className="mt-2 max-h-48 space-y-2 overflow-y-auto pr-1">
        {items.map((x, i) => {
          const [Icon, tone, word] = style[x.level]
          return (
            <li key={i} className="flex gap-2 text-[11px] leading-snug">
              <Icon className="mt-0.5 size-3 shrink-0" style={{ color: `var(${tone})` }} aria-label={word} />
              <span className="min-w-0 flex-1">{x.text}{x.to && <> <Link to={x.to} className="font-semibold text-primary hover:underline">{x.link}</Link></>}</span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function ReportOverview({ m, base }: { m: ReportMetrics; base: string }) {
  return (
    <div className="rp-in space-y-2.5">
      <Kpis m={m} />
      <div className="grid gap-2.5 md:grid-cols-2 lg:grid-cols-[1fr_1.2fr_1fr]">
        <Attendance m={m} /><Projects m={m} base={base} /><Progress m={m} />
      </div>
      <div className="grid gap-2.5 xl:grid-cols-[minmax(0,2.7fr)_minmax(0,1fr)]">
        <ArtistTable artists={m.artists} base={base} />
        <Remarks m={m} base={base} />
      </div>
    </div>
  )
}
