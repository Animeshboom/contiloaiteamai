import { useState } from "react"
import { useNavigate } from "react-router-dom"
import { Copy, Download, Eye, FileText, History, Info, MoreHorizontal, Pencil, RotateCw } from "lucide-react"

import { EmptyState, ErrorState, LoadingRows } from "@/components/common"
import { reportState, STATE_TONE } from "@/components/reports/status"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, Input, NativeSelect } from "@/components/ui/form-controls"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { formatDate, formatDateTime } from "@/lib/format"
import { useAction, useReport, useReports } from "@/lib/queries"
import { useReportTemplates } from "@/lib/report-queries"
import type { Report, ReportListItem } from "@/lib/types"
import { cn } from "@/lib/utils"

function Delivery({ id, onClose }: { id: number; onClose: () => void }) {
  const { data: r } = useReport(id)
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Delivery of report #{id}</DialogTitle></DialogHeader>
        {!r ? <LoadingRows rows={3} /> : (
          <dl className="grid grid-cols-[8rem_1fr] gap-y-2 text-sm">
            {[["Status", reportState(r)], ["Email recipients", r.recipients.join(", ") || "None"],
              ["Email sent", r.sent_at ? `${formatDateTime(r.sent_at)} by ${r.sent_by_name}` : "Not sent"],
              ["Email result", r.delivery_status ?? "—"], ["Error", r.email_error ?? "—"],
              ["Sent to admin", r.submitted_at ? `${formatDateTime(r.submitted_at)} by ${r.submitted_by_name ?? "—"}` : "Not sent"],
            ].map(([k, v]) => <div key={k} className="contents"><dt className="text-muted-foreground">{k}</dt><dd className="break-words">{v}</dd></div>)}
          </dl>
        )}
      </DialogContent>
    </Dialog>
  )
}

const uniq = (xs: (string | null | undefined)[]) => [...new Set(xs.filter(Boolean) as string[])].sort()

export function ReportHistory({ base, draftsOnly, limit, onViewAll }: { base: string; draftsOnly?: boolean; limit?: number; onViewAll?: () => void }) {
  const navigate = useNavigate()
  const [f, setF] = useState({ from: "", to: "", project: "", team: "", status: "", template: "", author: "" })
  const q = useReports({ date_from: f.from || undefined, date_to: f.to || undefined })
  const templates = useReportTemplates().data?.templates ?? []
  const templateName = (id?: string | null) => templates.find((t) => t.id === id)?.name ?? (id ? id : "Classic report")
  const [delivery, setDelivery] = useState<number | null>(null)
  const duplicate = useAction((id: number) => api.post<Report>(`/reports/${id}/duplicate`), {
    success: "Copied into a new draft", invalidate: [["reports"]], onSuccess: (r) => navigate(`${base}/${r.id}`),
  })

  const all = q.data ?? []
  const rows = all.filter((r) => (!f.project || r.project_label === f.project) && (!f.team || r.team_name === f.team)
    && (!f.status || reportState(r) === f.status) && (!f.template || templateName(r.template) === f.template)
    && (!f.author || r.created_by_name === f.author) && (!draftsOnly || reportState(r) === "Draft")).slice(0, limit)

  const actions = (r: ReportListItem) => {
    const items = [
      ["View", Eye, () => navigate(`${base}/${r.id}`), true],
      ["Edit draft", Pencil, () => navigate(`${base}/${r.id}`), reportState(r) === "Draft"],
      ["Retry delivery", RotateCw, () => navigate(`${base}/${r.id}`), r.status === "failed"],
      ["Duplicate", Copy, () => duplicate.mutate(r.id), true],
      ["Download PDF", Download, () => navigate(`${base}/${r.id}?print=1`), true],
      ["Delivery details", Info, () => setDelivery(r.id), true],
    ] as const
    const [view, ...more] = items.filter((x) => x[3])
    const size = cn("p-0", limit ? "size-7" : "size-9")
    return (
      <div className="flex justify-end gap-1">
        <Button variant="ghost" size="sm" className={size} title="View" aria-label={`View: report ${r.id}`} onClick={view[2]}><Eye className="size-4" /></Button>
        {limit && <Button variant="ghost" size="sm" className={size} title="Download PDF" aria-label={`Download PDF: report ${r.id}`} onClick={() => navigate(`${base}/${r.id}?print=1`)}><Download className="size-4" /></Button>}
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button variant="ghost" size="sm" className={size} aria-label={`More actions: report ${r.id}`}><MoreHorizontal className="size-4" /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            {more.map(([label, Icon, run]) => <DropdownMenuItem key={label} onSelect={run}><Icon />{label}</DropdownMenuItem>)}
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    )
  }
  const select = (key: keyof typeof f, label: string, all_: string, options: string[]) => (
    <Field label={label} htmlFor={`h-${key}`}>
      <NativeSelect id={`h-${key}`} value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })}>
        <option value="">{all_}</option>{options.map((o) => <option key={o}>{o}</option>)}
      </NativeSelect>
    </Field>
  )

  return (
    <section className="rp-card rp-in p-3" aria-label="Report history">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="rp-head" title="Every generated report is kept, including drafts and failed sends."><History />{draftsOnly ? "Continue a draft" : "Report history"}</h3>
        {onViewAll && <Button variant="outline" size="sm" className="h-7 text-[11px] text-primary" onClick={onViewAll}>View all reports</Button>}
      </div>
      {!draftsOnly && !limit && (
        <div className="mb-3 grid gap-2 sm:grid-cols-3 xl:grid-cols-7">
          <Field label="From date" htmlFor="h-from"><Input id="h-from" type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} /></Field>
          <Field label="To date" htmlFor="h-to"><Input id="h-to" type="date" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} /></Field>
          {select("project", "Report project", "All", uniq(all.map((r) => r.project_label)))}
          {select("team", "Report team", "All", uniq(all.map((r) => r.team_name)))}
          {select("status", "Status", "All", ["Draft", "Ready", "Sending", "Sent", "Sent to admin", "Failed"])}
          {select("template", "Template", "All", uniq(all.map((r) => templateName(r.template))))}
          {select("author", "Generated by", "Anyone", uniq(all.map((r) => r.created_by_name)))}
        </div>
      )}
      {q.error && !q.data ? <ErrorState error={q.error} onRetry={q.refetch} /> : q.isLoading ? <LoadingRows rows={3} />
        : !rows.length ? <EmptyState icon={<FileText />} title={draftsOnly ? "No drafts waiting" : all.length ? "No reports match" : "No reports yet"} description="Generate a report from the Overview tab." /> : (
          <>
            <div className="hidden overflow-x-auto lg:block">
              <table className={cn("w-full", limit ? "text-[11px]" : "text-xs")}>
                <thead className="border-b bg-muted/70 text-muted-foreground">
                  <tr>{(limit ? ["Date", "No.", "Subject", "Status", "Sent", "Issues", "Actions"] : ["Date", "No.", "Project", "Team", "Template", "Generated by", "Status", "Recipients", "Sent", "Issues", "Actions"]).map((h) => <th key={h} className="px-2 py-1.5 text-left font-semibold last:text-right">{h}</th>)}</tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="border-b transition-colors last:border-0 hover:bg-muted/50">
                      <td className="whitespace-nowrap px-2 py-2 font-medium">{formatDate(r.report_date)}</td>
                      <td className="px-2 py-2 tabular">#{r.id}</td>
                      {!limit && <td className="px-2 py-2">{r.project_label ?? "All projects"}</td>}
                      {limit ? <td className="w-full max-w-0 truncate px-2 py-1" title={r.subject}>{r.subject}</td> : <td className="px-2 py-2">{r.team_name ?? "Studio"}</td>}
                      {!limit && <td className="px-2 py-2">{templateName(r.template)}</td>}
                      {!limit && <td className="px-2 py-2">{r.created_by_name}</td>}
                      <td className="whitespace-nowrap px-2 py-1"><Badge tone={STATE_TONE[reportState(r)]} dot>{reportState(r)}</Badge></td>
                      {!limit && <td className="max-w-40 truncate px-2 py-2" title={r.recipients.join(", ")}>{r.recipients.length || "—"}</td>}
                      <td className="whitespace-nowrap px-2 py-2">{r.submitted_at || r.sent_at ? formatDateTime(r.submitted_at ?? r.sent_at) : "—"}</td>
                      <td className="whitespace-nowrap px-2 py-1">{r.issues ? <span className="text-warning" title={r.issues}>Has issues</span> : "—"}</td>
                      <td className="px-2 py-1">{actions(r)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ul className="grid gap-2 md:grid-cols-2 lg:hidden">
              {rows.map((r) => (
                <li key={r.id} className="rounded-lg border p-3">
                  <div className="flex items-center justify-between gap-2"><span className="text-sm font-semibold">{formatDate(r.report_date)} · #{r.id}</span><Badge tone={STATE_TONE[reportState(r)]} dot>{reportState(r)}</Badge></div>
                  <p className="mt-1 text-xs text-muted-foreground">{r.team_name ?? "Studio"} · {templateName(r.template)} · by {r.created_by_name}{r.issues ? " · has issues" : ""}</p>
                  {actions(r)}
                </li>
              ))}
            </ul>
          </>
        )}
      {delivery && <Delivery id={delivery} onClose={() => setDelivery(null)} />}
    </section>
  )
}
