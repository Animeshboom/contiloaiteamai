import { useEffect, useRef, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { useQueryClient } from "@tanstack/react-query"
import { AlertTriangle, ArrowLeft, Check, CheckCircle2, Compass, FileEdit, FolderOpen, MailCheck, MessageSquareReply, Save, Send, Undo2 } from "lucide-react"
import { toast } from "sonner"

import { ErrorState, LoadingRows } from "@/components/common"
import { LeadNotesCard } from "@/components/lead-notes"
import { ReportMetricsView } from "@/components/report-metrics"
import { AiStatusBadge, ReportStatusBadge } from "@/components/report-status"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ConfirmDialog } from "@/components/ui/dialog"
import { Checkbox, Field, Input, Textarea } from "@/components/ui/form-controls"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/misc"
import { api, errorMessage } from "@/lib/api"
import { useAuth } from "@/lib/auth-context"
import { formatDate, formatDateTime } from "@/lib/format"
import { useAction, useRecipients, useReport } from "@/lib/queries"
import type { Report } from "@/lib/types"
import { cn } from "@/lib/utils"

const STEPS = ["draft", "approved", "sent"] as const

function Steps({ status }: { status: Report["status"] }) {
  const idx = status === "failed" ? 1 : STEPS.indexOf(status as (typeof STEPS)[number])
  return (
    <ol className="flex items-center gap-2 text-xs">
      {["Draft & review", "Approved by lead", "Sent via Gmail"].map((label, i) => (
        <li key={label} className="flex items-center gap-2">
          <span className={cn("grid size-5 place-items-center rounded-full border font-mono text-[10px]",
            i < idx || status === "sent" ? "border-success bg-success/15 text-success" : i === idx ? "border-primary text-primary" : "text-muted-foreground")}>
            {i < idx || status === "sent" ? <Check className="size-3" /> : i + 1}
          </span>
          <span className={i <= idx ? "text-foreground" : "text-muted-foreground"}>{label}</span>
          {i < 2 && <span className="h-px w-6 bg-border" />}
        </li>
      ))}
    </ol>
  )
}

const sameList = (a: string[], b: string[]) => [...a].sort().join() === [...b].sort().join()

function Notice({ children, onDiscard }: { children: React.ReactNode; onDiscard?: () => void }) {
  return (
    <div role="alert" className="mb-4 flex flex-wrap items-center gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
      <AlertTriangle className="size-4 shrink-0 text-warning" />
      <span className="min-w-0 flex-1">{children}</span>
      {onDiscard && <Button variant="outline" size="sm" onClick={onDiscard}>Discard my changes</Button>}
    </div>
  )
}

export default function ReportDetailPage() {
  const { id } = useParams()
  const { user, config } = useAuth()
  const qc = useQueryClient()
  const base = user?.role === "admin" ? "/admin/reports" : "/lead/reports"
  const { data: r, isLoading, error, refetch } = useReport(Number(id))
  const recipientsQ = useRecipients()
  const authorized = (recipientsQ.data ?? []).filter((x) => x.is_active)

  const [subject, setSubject] = useState("")
  const [body, setBody] = useState("")
  const [recipients, setRecipients] = useState<string[]>([])
  const [confirm, setConfirm] = useState(false)
  const [sending, setSending] = useState(false)
  // The screen refreshes itself every few seconds. `known` is what the server last sent (or we last saved):
  // a field that differs from it is being edited, and new server data must not replace it.
  const known = useRef<{ id: number; subject: string; body: string; recipients: string[] } | null>(null)
  const [changedElsewhere, setChangedElsewhere] = useState(false)
  const loadServer = (from: Report) => {
    known.current = { id: from.id, subject: from.subject, body: from.body, recipients: from.recipients }
    setSubject(from.subject); setBody(from.body); setRecipients(from.recipients); setChangedElsewhere(false)
  }
  useEffect(() => {
    if (!r) return
    const was = known.current
    if (!was || was.id !== r.id) return loadServer(r)
    known.current = { id: r.id, subject: r.subject, body: r.body, recipients: r.recipients }
    let clash = false
    if (subject === was.subject) setSubject(r.subject)
    else if (r.subject !== was.subject && r.subject !== subject) clash = true
    if (body === was.body) setBody(r.body)
    else if (r.body !== was.body && r.body !== body) clash = true
    if (sameList(recipients, was.recipients)) setRecipients(r.recipients)
    else if (!sameList(r.recipients, was.recipients) && !sameList(r.recipients, recipients)) clash = true
    if (clash) setChangedElsewhere(true)
  }, [r?.id, r?.subject, r?.body, r?.recipients.join()]) // eslint-disable-line react-hooks/exhaustive-deps

  /** Save the edited text. Once sent to the admin only the recipients can still change. */
  async function patchText() {
    const locked = !!r?.submitted_at
    const sent = { subject, body, recipients }
    await api.patch(`/reports/${id}`, locked ? { recipients } : sent)
    known.current = { ...known.current!, ...(locked ? { recipients } : sent) }
    setChangedElsewhere(false)
  }

  const invalidate = [["report"], ["reports"], ["email-logs"]]
  const save = useAction(patchText, { success: "Draft saved", invalidate })
  const draft = useAction(() => api.post<Report>(`/reports/${id}/gmail-draft`), { success: "Saved to Gmail drafts (not sent)", invalidate })
  const revoke = useAction(() => api.post<Report>(`/reports/${id}/revoke`), { success: "Returned to draft", invalidate })
  const [issues, setIssues] = useState("")
  const [comment, setComment] = useState("")
  const [notesUnsaved, setNotesUnsaved] = useState(false)
  const knownIssues = useRef<{ id: number; text: string } | null>(null)
  useEffect(() => {
    if (!r) return
    const was = knownIssues.current
    knownIssues.current = { id: r.id, text: r.issues ?? "" }
    if (!was || was.id !== r.id || issues === was.text) setIssues(r.issues ?? "")
  }, [r?.id, r?.issues]) // eslint-disable-line react-hooks/exhaustive-deps
  const submitToAdmin = useAction(async () => {
    if (r?.status === "draft" && !r.submitted_at && (subject !== r.subject || body !== r.body)) await patchText()
    return api.post<Report>(`/reports/${id}/submit`, issues.trim() ? { issues: issues.trim() } : {})
  }, { success: "Sent to admin", invalidate: [...invalidate, ["notifications"]] })
  const reply = useAction(() => api.post<Report>(`/reports/${id}/comment`, { comment: comment.trim() }), {
    success: "Reply saved — the lead can see it", invalidate, onSuccess: () => setComment(""),
  })

  // A failed background refresh keeps the report (and what is being typed) on screen.
  if (error && !r) return <ErrorState error={error} onRetry={refetch} />
  if (isLoading || !r) return <LoadingRows />
  // Google Drive deliverable links collected into the report snapshot (optional field).
  type DeliverableLink = { artist_name?: string; scenes?: string[]; submitted_at?: string; url: string; work_description?: string }
  const deliverableLinks = ((r.metrics as { deliverable_links?: DeliverableLink[] } | null)?.deliverable_links) ?? []

  const isDraft = r.status === "draft"
  const isAdmin = user?.role === "admin"
  // With email off the in-app hand-off to the admin is the whole flow; hide the Gmail approve/send controls.
  const emailOn = config?.email_enabled !== false
  const locked = !!r.submitted_at
  const editable = isDraft && !locked
  const textDiffers = subject.trim() !== r.subject || body !== r.body
  const unsent = locked && !!known.current && textDiffers  // typed, but the report was sent without it
  const unsentIssues = locked && !isAdmin && !!issues.trim() && issues.trim() !== (r.issues ?? "").trim()
  const dirty = isDraft && ((editable && (subject !== r.subject || body !== r.body)) || !sameList(recipients, r.recipients))

  /** Explicit two-step action by the lead: approve exactly this text + recipients, then send. */
  async function approveAndSend() {
    setSending(true)
    try {
      if (isDraft) {
        if (dirty) await patchText()
        await api.post(`/reports/${id}/approve`, { recipients })
      }
      const res = await api.post<Report>(`/reports/${id}/send`)
      if (res.status === "sent") toast.success(`Report sent to ${res.recipients.length} recipient(s)`)
      else toast.error(`Delivery ${res.delivery_status}: ${res.email_error ?? "see details"}`)
    } catch (e) {
      toast.error(errorMessage(e))
    } finally {
      setSending(false)
      setConfirm(false)
      invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k }))
    }
  }

  return (
    <>
      <Button variant="ghost" size="sm" asChild className="-ml-2 mb-3"><Link to={base}><ArrowLeft />All reports</Link></Button>
      <div className="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs text-muted-foreground">Report #{r.id}</span>
            <ReportStatusBadge status={r.status} />
            <AiStatusBadge status={r.ai_status} />
          </div>
          <h1 className="mt-1 text-xl font-semibold tracking-tight">{formatDate(r.report_date, true)}</h1>
          <p className="text-sm text-muted-foreground">Generated by {r.created_by_name} · {formatDateTime(r.created_at)} · {r.metrics.as_of}</p>
        </div>
        {emailOn && <Steps status={r.status} />}
      </div>

      {!!error && (
        <Notice>Could not refresh: {errorMessage(error)} Your text is kept; it will try again.</Notice>
      )}
      {changedElsewhere && editable && dirty && (
        <Notice onDiscard={() => loadServer(r)}>
          This report changed somewhere else while you were editing. Your text is kept; saving replaces the other change.
        </Notice>
      )}
      {(unsent || unsentIssues) && (
        <Notice onDiscard={() => { loadServer(r); setIssues(r.issues ?? "") }}>
          The report was sent to the admin before your latest changes were saved, so they were not included.
          Copy anything you need before discarding.
        </Notice>
      )}

      {r.submitted_at ? (
        <div className="mb-4 flex gap-2 rounded-md border border-success/30 bg-success/5 px-3 py-2 text-sm">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" />
          <span>Sent to admin {formatDateTime(r.submitted_at)}{r.submitted_by_name ? ` by ${r.submitted_by_name}` : ""}.</span>
        </div>
      ) : isAdmin && (
        <div className="mb-4 rounded-md border bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
          Not sent by the lead yet{r.auto_generated ? " — this is the automatic 7 PM draft" : ""}.
        </div>
      )}
      {r.issues && (
        <div className="mb-4 rounded-md border border-warning/40 bg-warning/10 px-4 py-3">
          <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-warning"><AlertTriangle className="size-4" />Issues / remarks from the lead</div>
          <p className="whitespace-pre-wrap text-sm">{r.issues}</p>
        </div>
      )}
      {r.admin_comment && (
        <div className="mb-4 rounded-md border border-info/30 bg-info/5 px-4 py-3">
          <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-info"><MessageSquareReply className="size-4" />
            Reply from {r.admin_commented_by_name ?? "admin"}{r.admin_commented_at ? ` · ${formatDateTime(r.admin_commented_at)}` : ""}
          </div>
          <p className="whitespace-pre-wrap text-sm">{r.admin_comment}</p>
        </div>
      )}

      {r.ai_note && r.ai_status !== "template" && (
        <div className="mb-4 flex gap-2 rounded-md border border-warning/30 bg-warning/5 px-3 py-2 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" /><span>{r.ai_note}. The figures-only template was used instead.</span>
        </div>
      )}
      {r.status === "failed" && (
        <div className="mb-4 flex gap-2 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />
          <span>Delivery {r.delivery_status}: {r.email_error ?? "unknown error"}. Retry, or return it to draft to change recipients.</span>
        </div>
      )}
      {r.status === "sent" && (
        <div className="mb-4 flex gap-2 rounded-md border border-success/30 bg-success/5 px-3 py-2 text-sm">
          <MailCheck className="mt-0.5 size-4 shrink-0 text-success" />
          <span>Sent {formatDateTime(r.sent_at)} by {r.sent_by_name} to {r.recipients.join(", ")} · approved by {r.approved_by_name}
            {r.gmail_message_id && <> · Gmail ref <span className="font-mono text-xs">{r.gmail_message_id}</span></>}</span>
        </div>
      )}

      {/* Today's Google Drive Deliverables & Playblasts */}
      {deliverableLinks.length > 0 && (
        <Card className="mb-6 overflow-hidden">
          <CardHeader className="py-3 bg-muted/20 border-b">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FolderOpen className="size-4 text-blue-400" />
                <CardTitle className="text-sm font-semibold">Today's Google Drive Deliverables &amp; Playblasts</CardTitle>
              </div>
              <span className="text-xs text-muted-foreground font-mono">
                {deliverableLinks.length} submission{deliverableLinks.length === 1 ? "" : "s"}
              </span>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="divide-y text-xs">
              {deliverableLinks.map((dl, idx) => (
                <div key={idx} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 hover:bg-muted/30 transition-colors">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-foreground">{dl.artist_name}</span>
                    <span className="text-muted-foreground">·</span>
                    <span className="font-mono text-primary font-medium">
                      {dl.scenes?.join(", ") || "General"}
                    </span>
                    {dl.submitted_at && <span className="text-muted-foreground">at {dl.submitted_at}</span>}
                    {dl.work_description && (
                      <span className="text-muted-foreground truncate max-w-xs italic">— {dl.work_description}</span>
                    )}
                  </div>
                  <a
                    href={dl.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-3 py-1 font-semibold text-white shadow hover:bg-blue-500 transition-colors"
                  >
                    <FolderOpen className="size-3.5" />
                    Open in Google Drive ↗
                  </a>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]">
        <Card>
          <CardHeader>
            <CardTitle>{emailOn ? "Email" : "Report"}</CardTitle>
            <CardDescription>
              {locked ? "Sent to the admin, so it is locked. To correct it, generate a new report and send that." : !isDraft ? "Locked after approval. Return to draft to edit." : emailOn ? "Edit freely. What you approve is exactly what is sent." : "Edit freely, then send it to the admin."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Tabs defaultValue={isDraft ? "edit" : "preview"}>
              <TabsList>
                <TabsTrigger value="edit"><FileEdit className="mr-1 size-3.5" />Edit</TabsTrigger>
                <TabsTrigger value="preview">Preview</TabsTrigger>
              </TabsList>
              <TabsContent value="edit" className="grid gap-4">
                <Field label="Subject" htmlFor="rp-subj"><Input id="rp-subj" value={subject} disabled={!editable} onChange={(e) => setSubject(e.target.value)} /></Field>
                <Field label="Body (plain text)" htmlFor="rp-body">
                  <Textarea id="rp-body" value={body} disabled={!editable} onChange={(e) => setBody(e.target.value)} className="min-h-[34rem] font-mono text-xs leading-relaxed" />
                </Field>
              </TabsContent>
              <TabsContent value="preview">
                <div className="overflow-hidden rounded-md border bg-background/60">
                  <div className="space-y-1 border-b px-4 py-3 text-sm">
                    {emailOn && <div><span className="inline-block w-16 text-muted-foreground">To</span>{recipients.join(", ") || <span className="text-destructive">no recipients</span>}</div>}
                    <div><span className="inline-block w-16 text-muted-foreground">Subject</span><span className="font-medium">{subject}</span></div>
                    {emailOn && <div><span className="inline-block w-16 text-muted-foreground">Via</span>{config?.email_provider === "mcp" ? "Gmail MCP server" : "In-process"} · {config?.gmail_backend === "gmail" ? "Gmail API" : "mock (.eml)"}</div>}
                  </div>
                  <pre className="max-h-[40rem] overflow-auto whitespace-pre-wrap px-4 py-3 font-mono text-xs leading-relaxed">{body}</pre>
                </div>
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>

        <div className="space-y-6">
          <LeadNotesCard report={r} editable={!isAdmin && isDraft && !r.submitted_at} onUnsavedChange={setNotesUnsaved}
            beforeSave={async () => { if (dirty) await patchText() }} />
          {!isAdmin && (
            <Card>
              <CardHeader>
                <CardTitle>Send to admin</CardTitle>
                <CardDescription>The admin sees this report in the app with your issues at the top.</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3">
                <Field label="Issues / remarks (optional)" htmlFor="rp-issues">
                  <Textarea id="rp-issues" rows={4} maxLength={4000} value={issues} disabled={!!r.submitted_at} onChange={(e) => setIssues(e.target.value)}
                    placeholder="e.g. Render farm down 2 hours; SC05 slips to tomorrow." />
                </Field>
                {editable && <Button variant="outline" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(undefined)}><Save />Save draft</Button>}
                {notesUnsaved && editable && <p className="text-xs text-warning">Save your team lead notes first, so they reach the admin.</p>}
                <Button disabled={!!r.submitted_at || (notesUnsaved && editable)} loading={submitToAdmin.isPending} onClick={() => submitToAdmin.mutate(undefined)}>
                  <Send />{r.submitted_at ? `Sent to admin at ${formatDateTime(r.submitted_at)}` : "Send to admin"}
                </Button>
              </CardContent>
            </Card>
          )}
          {isAdmin && (
            <Card className="border-primary/40 shadow-sm">
              <CardHeader>
                <div className="flex items-center gap-2">
                  <Compass className="size-4 text-primary" />
                  <CardTitle className="text-base font-semibold">Executive Direction for Tomorrow</CardTitle>
                </div>
                <CardDescription>
                  Your feedback and directions are shown on this report and directly prime the Team Lead's morning standup.
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3">
                <div className="flex flex-wrap gap-1.5">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="text-xs h-7"
                    onClick={() => setComment((prev) => (prev ? prev + " " : "") + "[APPROVED] Approved scenes for comp. Focus team on the next sequence for tomorrow morning standup.")}
                  >
                    + Approved for Tomorrow
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="text-xs h-7"
                    onClick={() => setComment((prev) => (prev ? prev + " " : "") + "[ACTION REQUIRED] Revisions requested on lighting and shot timing. Prioritize in tomorrow morning standup.")}
                  >
                    + Changes Required
                  </Button>
                </div>
                <Textarea
                  aria-label="Executive Feedback & Standup Direction"
                  rows={4}
                  maxLength={4000}
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="e.g. Approved SC01-08 for final comp. In tomorrow's morning standup, prioritize Gurukul classroom background and lighting fixes on SC04."
                />
                <Button disabled={!comment.trim()} loading={reply.isPending} onClick={() => reply.mutate(undefined)}>
                  <MessageSquareReply />Save Direction for Morning Standup
                </Button>
              </CardContent>
            </Card>
          )}
          {emailOn && <Card>
            <CardHeader>
              <CardTitle>Recipients</CardTitle>
              <CardDescription>Only authorized management addresses (configured by an admin) can receive reports.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {authorized.map((a) => (
                <label key={a.id} className="flex items-center gap-2 text-sm cursor-pointer">
                  <Checkbox disabled={!isDraft} checked={recipients.includes(a.email)}
                    onCheckedChange={(c) => setRecipients(c ? [...recipients, a.email] : recipients.filter((x) => x !== a.email))} />
                  <span>{a.name}</span><span className="ml-auto font-mono text-xs text-muted-foreground">{a.email}</span>
                </label>
              ))}
              {authorized.length === 0 && <p className="text-sm text-warning">No authorized recipients configured. Ask an admin to add them in Settings.</p>}
            </CardContent>
          </Card>}

          {emailOn && <Card>
            <CardHeader><CardTitle>Email actions</CardTitle></CardHeader>
            <CardContent className="grid gap-2">
              {isDraft && (
                <>
                  <Button variant="outline" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(undefined)}><Save />Save draft</Button>
                  <Button variant="outline" loading={draft.isPending} disabled={dirty || unsent || recipients.length === 0} onClick={() => draft.mutate(undefined)}
                    title={dirty ? "Save first" : undefined}><MailCheck />Save to Gmail drafts</Button>
                  <Button disabled={unsent || recipients.length === 0 || body.trim().length < 10} onClick={() => setConfirm(true)}><Send />Approve &amp; send…</Button>
                </>
              )}
              {(r.status === "approved" || r.status === "failed") && (
                <>
                  <Button loading={sending} onClick={() => setConfirm(true)}><Send />{r.status === "failed" ? "Retry send" : "Send now"}</Button>
                  <Button variant="outline" loading={revoke.isPending} onClick={() => revoke.mutate(undefined)}><Undo2 />Return to draft</Button>
                </>
              )}
              {r.status === "sent" && <p className="text-sm text-muted-foreground">This report has been delivered and is kept in history.</p>}
              {r.gmail_draft_id && r.status !== "sent" && <p className="text-xs text-muted-foreground">Gmail draft saved ({r.gmail_draft_id}).</p>}
            </CardContent>
          </Card>}

          <ReportMetricsView m={r.metrics} compact />
        </div>
      </div>

      <ConfirmDialog
        open={confirm} onOpenChange={setConfirm} loading={sending} confirmLabel={isDraft ? "Approve & send" : "Send"}
        title={isDraft ? "Approve and send this report?" : "Send this approved report?"}
        description={<>
          “{subject}” will be sent from the studio Gmail account to <strong>{recipients.join(", ")}</strong>.
          {isDraft && " You are approving exactly this text and recipient list."} This cannot be unsent.
        </>}
        onConfirm={approveAndSend}
      />
    </>
  )
}
