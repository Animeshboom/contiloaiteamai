import { Fragment, useState } from "react"
import { Link } from "react-router-dom"
import { ArrowUpDown, ChevronDown, Search, Users } from "lucide-react"

import { AssignmentStatusBadge, AttendanceBadge } from "@/components/common"
import { Input, NativeSelect } from "@/components/ui/form-controls"
import { Skeleton } from "@/components/ui/misc"
import { formatDateTime, initials } from "@/lib/format"
import { useArtistAssignments } from "@/lib/report-queries"
import type { ArtistMetrics } from "@/lib/types"
import { cn } from "@/lib/utils"

const COLUMNS = [
  ["active_assignments", "Active"], ["scenes_submitted", "Submitted"], ["scenes_approved", "Approved"],
  ["scenes_rejected", "Rejected"], ["pending_reviews", "Pending"], ["delayed_assignments", "Delayed"],
] as const
type Key = "name" | (typeof COLUMNS)[number][0]

const CONCERNS: Record<string, (a: ArtistMetrics) => boolean> = {
  attention: (a) => a.delayed_assignments > 0 || a.scenes_rejected > 0 || (a.attendance === "absent" && a.active_assignments > 0),
  delayed: (a) => a.delayed_assignments > 0,
  pending: (a) => a.pending_reviews > 0,
  submitted: (a) => a.scenes_submitted > 0,
}

function Avatar({ name }: { name: string }) {
  return <span aria-hidden className="grid size-7 shrink-0 place-items-center rounded-full bg-primary/10 text-[10px] font-semibold text-primary">{initials(name)}</span>
}

/** The artist's open work, fetched only when their row is opened. */
function OpenWork({ artist, base }: { artist: ArtistMetrics; base: string }) {
  const q = useArtistAssignments(artist.user_id)
  if (!artist.user_id) return <p className="text-xs text-muted-foreground">Details are not stored in this older report.</p>
  if (q.isLoading) return <Skeleton className="h-10 w-full" />
  if (q.error) return <p className="text-xs text-destructive">Could not load assignments.</p>
  const open = (q.data ?? []).filter((a) => a.assignees.some((x) => x.user_id === artist.user_id && !["approved", "completed", "reassigned"].includes(x.status)))
  return (
    <div className="space-y-2">
      {!open.length && <p className="text-xs text-muted-foreground">No open assignments.</p>}
      {open.map((a) => {
        const mine = a.assignees.find((x) => x.user_id === artist.user_id)!
        return (
          <div key={a.id} className="flex flex-wrap items-center gap-2 text-xs">
            <span className="min-w-0 flex-1 font-medium">{a.title}</span>
            <span className="text-muted-foreground">due {formatDateTime(a.deadline)}</span>
            <AssignmentStatusBadge status={mine.status} />
          </div>
        )
      })}
      <Link to={`${base}/${base === "/admin" ? "employees" : "artists"}`} className="inline-block text-xs font-medium text-primary hover:underline">
        Open the {base === "/admin" ? "employees" : "artists"} page
      </Link>
    </div>
  )
}

export function ArtistTable({ artists, base }: { artists: ArtistMetrics[]; base: string }) {
  const [search, setSearch] = useState("")
  const [attendance, setAttendance] = useState("")
  const [concern, setConcern] = useState("")
  const [sort, setSort] = useState<{ key: Key; dir: 1 | -1 }>({ key: "name", dir: 1 })
  const [openName, setOpenName] = useState("")

  const rows = artists
    .filter((a) => a.name.toLowerCase().includes(search.trim().toLowerCase())
      && (!attendance || a.attendance === attendance) && (!concern || CONCERNS[concern](a)))
    .sort((a, b) => sort.dir * (sort.key === "name" ? a.name.localeCompare(b.name) : a[sort.key] - b[sort.key]) || a.name.localeCompare(b.name))
  const by = (key: Key) => setSort((s) => ({ key, dir: s.key === key ? (s.dir === 1 ? -1 : 1) : key === "name" ? 1 : -1 }))
  const toggle = (name: string) => setOpenName((n) => (n === name ? "" : name))
  const header = (key: Key, label: string, right = true) => (
    <th key={key} aria-sort={sort.key === key ? (sort.dir === 1 ? "ascending" : "descending") : "none"} className={cn("px-1 py-1.5 font-semibold", right ? "text-right" : "text-left")}>
      <button type="button" onClick={() => by(key)} className="inline-flex cursor-pointer items-center gap-0.5 hover:text-foreground">
        {label}{sort.key === key && <ArrowUpDown className="size-2.5 text-primary" />}
      </button>
    </th>
  )

  return (
    <section className="rp-card min-w-0 p-3" aria-label="Artist performance">
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <h3 className="rp-head mr-auto"><Users />Artist performance</h3>
        <label className="relative w-full sm:w-28">
          <span className="sr-only">Search artists</span>
          <Search className="absolute left-2 top-1/2 size-3 -translate-y-1/2 text-muted-foreground" />
          <Input className="rp-mini pl-6" placeholder="Search artists" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <div className="w-[calc(50%-0.2rem)] sm:w-28">
          <NativeSelect className="rp-mini" aria-label="Filter by attendance" value={attendance} onChange={(e) => setAttendance(e.target.value)}>
            <option value="">Attendance</option><option value="present">Present</option><option value="half_day">Half day</option>
            <option value="leave">On leave</option><option value="absent">Absent</option><option value="not_checked_in">Not checked in</option>
          </NativeSelect>
        </div>
        <div className="w-[calc(50%-0.2rem)] sm:w-28">
          <NativeSelect className="rp-mini" aria-label="Filter by performance" value={concern} onChange={(e) => setConcern(e.target.value)}>
            <option value="">Everyone</option><option value="attention">Needs attention</option><option value="delayed">Has delayed work</option>
            <option value="pending">Awaiting review</option><option value="submitted">Submitted today</option>
          </NativeSelect>
        </div>
      </div>
      {!rows.length && <p className="py-6 text-center text-sm text-muted-foreground">No artists match.</p>}

      {rows.length > 0 && (
        <div className="hidden max-h-48 overflow-auto lg:block">
          <table className="w-full text-[11px]">
            <thead className="sticky top-0 z-10 border-b bg-muted text-[10px] text-muted-foreground">
              <tr>{header("name", "Artist", false)}<th className="px-1 py-1.5 text-left font-semibold">Attendance</th>{COLUMNS.map(([k, l]) => header(k, l))}</tr>
            </thead>
            <tbody>
              {rows.map((a) => (
                <Fragment key={a.name}>
                  <tr className="border-b transition-colors hover:bg-muted/50">
                    <td className="px-1.5 py-1">
                      <button type="button" aria-expanded={openName === a.name} onClick={() => toggle(a.name)} className="flex cursor-pointer items-center gap-1.5 text-left">
                        <Avatar name={a.name} />
                        <span className="min-w-0"><span className="block max-w-24 truncate font-semibold leading-tight 2xl:max-w-52" title={a.name}>{a.name}</span><span className="block text-[10px] leading-tight text-muted-foreground">{a.job_title ?? ""}</span></span>
                        <ChevronDown className={cn("size-3 shrink-0 text-muted-foreground transition-transform", openName === a.name && "rotate-180")} />
                      </button>
                    </td>
                    <td className="whitespace-nowrap px-1 py-1"><AttendanceBadge status={a.attendance} /></td>
                    {COLUMNS.map(([k]) => <td key={k} className={cn("px-1 py-1 text-right tabular", k === "delayed_assignments" && a[k] > 0 && "font-semibold text-destructive")}>{a[k]}</td>)}
                  </tr>
                  {openName === a.name && <tr className="border-b bg-muted/40"><td colSpan={8} className="rp-in px-12 py-3"><OpenWork artist={a} base={base} /></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ul className="grid gap-3 md:grid-cols-2 lg:hidden">
        {rows.map((a) => (
          <li key={a.name} className="rounded-lg border p-3">
            <button type="button" aria-expanded={openName === a.name} onClick={() => toggle(a.name)} className="flex min-h-11 w-full cursor-pointer items-center gap-2 text-left">
              <Avatar name={a.name} />
              <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{a.name}</span><span className="block text-xs text-muted-foreground">{a.job_title ?? ""}</span></span>
              <AttendanceBadge status={a.attendance} />
            </button>
            <dl className="mt-2 grid grid-cols-3 gap-2 text-center">
              {COLUMNS.map(([k, l]) => (
                <div key={k} className="rounded-md bg-muted/60 py-1.5">
                  <dd className={cn("text-base font-semibold tabular", k === "delayed_assignments" && a[k] > 0 && "text-destructive")}>{a[k]}</dd>
                  <dt className="text-[11px] text-muted-foreground">{l}</dt>
                </div>
              ))}
            </dl>
            {openName === a.name && <div className="rp-in mt-3 border-t pt-3"><OpenWork artist={a} base={base} /></div>}
          </li>
        ))}
      </ul>
    </section>
  )
}
