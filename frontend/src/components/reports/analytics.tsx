import { useState } from "react"
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import { EmptyState, ErrorState, LoadingRows } from "@/components/common"
import { Field, Input } from "@/components/ui/form-controls"
import { formatDate } from "@/lib/format"
import { useReportAnalytics } from "@/lib/report-queries"

const daysBefore = (day: string, n: number) => new Date(Date.parse(`${day}T00:00:00Z`) - n * 86400000).toISOString().slice(0, 10)

function ChartCard({ title, note, empty, children }: { title: string; note?: string; empty: boolean; children: React.ReactElement }) {
  return (
    <section className="rp-card min-w-0 p-4" aria-label={title}>
      <h3 className="text-sm font-semibold">{title}</h3>
      {note && <p className="text-[11px] text-muted-foreground">{note}</p>}
      {empty ? <p className="py-12 text-center text-sm text-muted-foreground">No records for these dates.</p>
        : <div className="mt-2 h-56 text-xs"><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>}
    </section>
  )
}

export function ReportAnalyticsView({ today, teamId }: { today: string; teamId?: string }) {
  const [from, setFrom] = useState(() => daysBefore(today, 13))
  const [to, setTo] = useState(today)
  const q = useReportAnalytics({ date_from: from, date_to: to, team_id: teamId || undefined })
  const days = (q.data?.days ?? []).map((d) => ({ ...d, label: `${d.date.slice(8)}/${d.date.slice(5, 7)}${d.partial ? "*" : ""}` }))
  const work = days.filter((d) => d.has_data), seen = days.filter((d) => d.has_attendance)
  const partial = days.some((d) => d.partial)
  const axes = [
    <CartesianGrid key="g" vertical={false} stroke="var(--border)" />,
    <XAxis key="x" dataKey="label" stroke="var(--muted-foreground)" tickLine={false} />,
    <YAxis key="y" allowDecimals={false} width={28} stroke="var(--muted-foreground)" tickLine={false} axisLine={false} />,
    <Tooltip key="t" cursor={{ fill: "var(--muted)" }} contentStyle={{ background: "var(--popover)", border: "1px solid var(--border)", borderRadius: 8, color: "var(--foreground)" }} />,
    <Legend key="l" formatter={(v) => <span style={{ color: "var(--foreground)" }}>{v}</span>} />,
  ]
  const bar = (key: string, name: string, tone: string, stack?: string) =>
    <Bar dataKey={key} name={name} fill={`var(${tone})`} stackId={stack} stroke="var(--card)" strokeWidth={2} radius={stack ? 0 : [4, 4, 0, 0]} isAnimationActive={false} />

  return (
    <div className="rp-in space-y-3">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Analytics from" htmlFor="an-from"><Input id="an-from" type="date" max={to} value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Field label="Analytics to" htmlFor="an-to"><Input id="an-to" type="date" min={from} max={today} value={to} onChange={(e) => setTo(e.target.value)} /></Field>
        <p className="flex-1 text-[11px] text-muted-foreground">
          Up to 31 days, calculated from today’s records. Days with no records are left out.{partial && " * Today is still in progress, so do not compare it with full days."}
        </p>
      </div>
      {q.error ? <ErrorState error={q.error} onRetry={q.refetch} /> : !q.data ? <LoadingRows /> : !work.length ? <EmptyState title="No records in this range" description="Pick other dates." /> : (
        <>
          <div className="grid gap-3 lg:grid-cols-2">
            <ChartCard title="Scenes submitted, approved and rejected" empty={!work.length}>
              <BarChart data={work}>{axes}{bar("scenes_submitted", "Submitted", "--rp-blue")}{bar("scenes_approved", "Approved", "--rp-green")}{bar("scenes_rejected", "Rejected", "--rp-red")}</BarChart>
            </ChartCard>
            <ChartCard title="Attendance" note="Only days with attendance records" empty={!seen.length}>
              <BarChart data={seen}>{axes}{bar("present", "Present", "--rp-green", "a")}{bar("on_leave", "On leave", "--rp-blue", "a")}{bar("absent", "Absent", "--rp-red", "a")}</BarChart>
            </ChartCard>
            <ChartCard title="Delayed assignments" note="Past deadline and not approved at the end of each day" empty={!work.length}>
              <LineChart data={work}>{axes}<Line dataKey="delayed_assignments" name="Delayed" stroke="var(--rp-red)" strokeWidth={2} dot={{ r: 4 }} isAnimationActive={false} /></LineChart>
            </ChartCard>
            <ChartCard title="Project comparison" note="Scenes over the whole range" empty={!q.data.projects.length}>
              <BarChart data={q.data.projects.map((p) => ({ ...p, label: p.code }))}>{axes}{bar("scenes_submitted", "Submitted", "--rp-blue")}{bar("scenes_approved", "Approved", "--rp-green")}{bar("scenes_rejected", "Rejected", "--rp-red")}</BarChart>
            </ChartCard>
          </div>
          <section className="rp-card p-4" aria-label="Artist performance over the range">
            <h3 className="mb-2 text-sm font-semibold">Artist performance, {formatDate(from)} to {formatDate(to)}</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="border-b text-muted-foreground"><tr>{["Artist", "Days present", "Submitted", "Approved", "Rejected"].map((h, i) => <th key={h} className={`px-1 py-1.5 font-medium ${i ? "text-right" : "text-left"}`}>{h}</th>)}</tr></thead>
                <tbody>{q.data.artists.map((a) => (
                  <tr key={a.user_id} className="border-b last:border-0"><td className="px-1 py-1.5">{a.name}</td>
                    {[a.days_present, a.scenes_submitted, a.scenes_approved, a.scenes_rejected].map((v, i) => <td key={i} className="px-1 py-1.5 text-right tabular">{v}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  )
}
