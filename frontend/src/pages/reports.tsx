import { useEffect, useState } from "react"
import { createPortal } from "react-dom"
import { Link, useNavigate, useSearchParams } from "react-router-dom"
import { BarChart3, CalendarCheck, CalendarDays, ChevronDown, Clapperboard, Eye, FileEdit, Film, History, LayoutGrid, LayoutTemplate, Sparkles, Users, UsersRound } from "lucide-react"

import { ErrorState, LoadingRows } from "@/components/common"
import { ReportAnalyticsView } from "@/components/reports/analytics"
import { ReportBanner } from "@/components/reports/banner"
import { ReportHistory } from "@/components/reports/history"
import { ReportOverview } from "@/components/reports/overview"
import { TemplateGallery, TEMPLATE_ICONS } from "@/components/reports/templates"
import { WorkflowSteps } from "@/components/reports/steps"
import "@/components/reports/reports.css"
import { TeamReportStatusCard } from "@/components/team-report-status"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input, NativeSelect } from "@/components/ui/form-controls"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/misc"
import { api } from "@/lib/api"
import { useAuth, useStudioDay } from "@/lib/auth-context"
import { useAction, useProject, useProjects, useReportMetrics, useTeams, useUsers } from "@/lib/queries"
import { useReportTemplates } from "@/lib/report-queries"
import type { Report } from "@/lib/types"
import { cn } from "@/lib/utils"

const TABS = [
  ["overview", "Overview", LayoutGrid], ["editor", "Report Editor", FileEdit], ["templates", "Templates", LayoutTemplate],
  ["history", "Report History", History], ["analytics", "Analytics", BarChart3],
] as const

// The overview offers the everyday templates; "View all" has the rest. A chosen one of those takes the last place.
const SHORT: Record<string, string> = {
  standard: "Standard Production", executive: "Executive Summary", department: "Department Report", client: "Client Update",
  custom: "Custom", risk: "Risk Report", attendance: "Attendance & Team",
}
const QUICK = ["standard", "executive", "department", "client", "custom"]

export default function ReportsPage() {
  const { user, config } = useAuth()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const isAdmin = user?.role === "admin"
  const root = isAdmin ? "/admin" : "/lead"
  const base = `${root}/reports`
  const tab = TABS.some(([id]) => id === params.get("tab")) ? params.get("tab")! : "overview"
  const openTab = (id: string) => setParams(id === "overview" ? {} : { tab: id }, { replace: true })

  // Deep links from notifications (?open=ID)
  const openId = params.get("open")
  useEffect(() => { if (openId) navigate(`${base}/${openId}`, { replace: true }) }, [openId, base, navigate])

  const [day, setDay, today] = useStudioDay()
  const [projectId, setProjectId] = useState("")
  const [episodeId, setEpisodeId] = useState("")
  const [artistId, setArtistId] = useState("")
  const [teamId, setTeamId] = useState("")
  const [useAi, setUseAi] = useState(true)
  const [template, setTemplate] = useState("standard")
  const [previewing, setPreviewing] = useState(false)
  const [panelOpen, setPanelOpen] = useState(false)  // phones only: the panel starts folded
  const [slot, setSlot] = useState<HTMLElement | null>(null)
  useEffect(() => setSlot(document.getElementById("st-header-slot")), [])

  const projects = useProjects()
  const project = useProject(projectId ? Number(projectId) : undefined)
  const artists = useUsers({ role: "artist" })
  const teams = useTeams()
  const catalogue = useReportTemplates().data
  const templates = catalogue?.templates ?? []
  const chosen = templates.find((t) => t.id === template)
  // A lead with several teams makes one report per team.
  const mustPick = !isAdmin && (teams.data?.length ?? 0) > 1
  const chosenTeam = isAdmin || mustPick ? teamId : ""
  const metrics = useReportMetrics({
    report_date: day || undefined, project_id: projectId || undefined, episode_id: episodeId || undefined,
    artist_id: artistId || undefined, team_id: chosenTeam || undefined,
  })
  const aiOn = useAi && !!config?.ai_enabled && template !== "client"
  const chooseProject = (id: string) => { setProjectId(id); setEpisodeId("") }

  const generate = useAction(
    () => api.post<Report>("/reports", {
      report_date: day, project_id: projectId ? Number(projectId) : null, episode_id: episodeId ? Number(episodeId) : null,
      artist_id: artistId ? Number(artistId) : null, team_id: chosenTeam ? Number(chosenTeam) : null, use_ai: aiOn, template,
    }),
    { success: config?.email_enabled === false ? "Report drafted — review it, then send it to the admin" : "Report drafted — review it before sending", invalidate: [["reports"], ["notifications"]], onSuccess: (r) => navigate(`${base}/${r.id}`) },
  )

  const projectOptions = projects.data?.map((p) => <option key={p.id} value={p.id}>{p.code} — {p.title}</option>)
  const teamName = teams.data?.find((t) => String(t.id) === chosenTeam)?.name ?? (isAdmin ? "All teams" : mustPick ? "Both teams" : teams.data?.[0]?.name ?? "Your team")

  const quick = QUICK.includes(template) ? QUICK : [...QUICK.slice(0, -1), template]
  const jump = () => { setPanelOpen(true); document.getElementById("create-report")?.scrollIntoView({ behavior: "smooth" }) }
  const scope = (label: string, id: string, Icon: typeof Users, control: React.ReactNode) => (
    <div key={id} className="grid grid-cols-[1rem_4rem_minmax(0,1fr)] items-center gap-2 border-b px-2 py-1 last:border-0">
      <Icon className="size-3.5 text-muted-foreground" aria-hidden />
      <label htmlFor={id} className="text-[11px] font-semibold">{label}</label>
      {control}
    </div>
  )

  const panel = (
    <section id="create-report" className="rp-card scroll-mt-20 self-start overflow-hidden" aria-label="Generate report">
      <div className="flex items-center gap-3 bg-gradient-to-r from-[#5a0f20] to-[#b51e35] p-3 text-white">
        <Sparkles className="size-7 shrink-0 text-[#ffd98a]" />
        <div className="min-w-0 flex-1">
          <h3 className="text-base font-extrabold leading-tight">Generate Report</h3>
          <p className="text-[11px] text-white/85">From the day's records. Nothing is sent until you send it.</p>
        </div>
        <button type="button" className="grid size-9 place-items-center rounded-lg border border-white/30 md:hidden" aria-expanded={panelOpen} aria-label="Show report options" onClick={() => setPanelOpen(!panelOpen)}>
          <ChevronDown className={cn("size-4 transition-transform", panelOpen && "rotate-180")} />
        </button>
      </div>
      <div className={cn("space-y-3 p-3", !panelOpen && "max-md:hidden")}>
        <div>
          <p className="mb-1.5 flex items-center justify-between text-xs font-bold">Choose a template
            <button type="button" className="cursor-pointer text-[11px] font-semibold text-primary hover:underline" onClick={() => openTab("templates")}>View all</button></p>
          <div className="grid grid-cols-5 gap-1.5">
            {quick.map((id) => {
              const t = templates.find((x) => x.id === id)
              if (!t) return null
              const Icon = TEMPLATE_ICONS[id] ?? TEMPLATE_ICONS.standard
              return (
                <button key={id} type="button" title={`${t.name}: ${t.description}`} aria-label={t.name} aria-pressed={template === id} onClick={() => setTemplate(id)}
                  className={cn("flex min-h-[4.25rem] cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border px-0.5 py-1.5 text-center text-[10px] font-semibold leading-tight transition-colors", template === id ? "border-primary bg-primary/10 text-primary ring-1 ring-primary" : "bg-card hover:bg-muted")}>
                  <Icon className="size-5" />{SHORT[id] ?? t.name}
                </button>
              )
            })}
          </div>
        </div>

        <div>
          <p className="mb-1 text-xs font-bold">Report scope</p>
          <div className="rounded-lg border">
            {scope("Date", "r-date", CalendarDays, <Input className="rp-mini" id="r-date" type="date" max={today} value={day} onChange={(e) => setDay(e.target.value)} />)}
            {(isAdmin || mustPick) && scope("Team", "r-team", UsersRound,
              <NativeSelect className="rp-mini" id="r-team" value={teamId} onChange={(e) => setTeamId(e.target.value)}>
                <option value="">{mustPick ? "Choose a team" : "All teams"}</option>
                {teams.data?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </NativeSelect>)}
            {scope("Project", "r-proj", Film, <NativeSelect className="rp-mini" id="r-proj" value={projectId} onChange={(e) => chooseProject(e.target.value)}><option value="">All projects</option>{projectOptions}</NativeSelect>)}
            {scope("Episode", "r-ep", Clapperboard,
              <NativeSelect className="rp-mini" id="r-ep" value={episodeId} disabled={!projectId} onChange={(e) => setEpisodeId(e.target.value)}>
                <option value="">All episodes</option>
                {project.data?.episodes.map((e) => <option key={e.id} value={e.id}>EP{String(e.episode_number).padStart(2, "0")} {e.title}</option>)}
              </NativeSelect>)}
            {scope("Artist", "r-artist", Users,
              <NativeSelect className="rp-mini" id="r-artist" value={artistId} onChange={(e) => setArtistId(e.target.value)}>
                <option value="">All artists</option>
                {artists.data?.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
              </NativeSelect>)}
          </div>
        </div>

        <fieldset className="space-y-2 text-[11px]">
          <legend className="mb-1 text-xs font-bold">Narrative mode</legend>
          <label className="flex cursor-pointer items-start gap-2"><input type="radio" name="narrative" className="mt-0.5 accent-[var(--primary)]" checked={!aiOn} onChange={() => setUseAi(false)} />
            <span><span className="font-semibold">Template narrative (no API key)</span><span className="block text-muted-foreground">Clear wording written from the records.</span></span></label>
          <label className="flex cursor-pointer items-start gap-2"><input type="radio" name="narrative" className="mt-0.5 accent-[var(--primary)]" checked={aiOn} disabled={!config?.ai_enabled || template === "client"} onChange={() => setUseAi(true)} />
            <span><span className="font-semibold">AI-enhanced narrative</span><span className="block text-muted-foreground">
              {template === "client" ? "Client updates use fixed wording." : config?.ai_enabled ? `Uses ${config.ai_provider ?? "your AI provider"}; figures are checked.` : "An admin can add an AI key in Settings."}</span></span></label>
        </fieldset>

        <div className="flex gap-2">
          <Button className="h-10 flex-1" onClick={() => generate.mutate(undefined)} loading={generate.isPending} disabled={!day || (mustPick && !teamId)}><Sparkles />Generate report</Button>
          <Button variant="outline" className="h-10" onClick={() => setPreviewing(true)} disabled={!metrics.data}><Eye />Preview</Button>
        </div>
        {generate.isError && <p role="alert" className="text-xs text-destructive">The report was not created. You can try again.</p>}
      </div>
    </section>
  )

  const overview = metrics.error && !metrics.data ? <ErrorState error={metrics.error} onRetry={metrics.refetch} />
    : !metrics.data ? <LoadingRows /> : <ReportOverview m={metrics.data} base={root} />

  const bar = (
    <>
      <nav aria-label="Breadcrumb" className="mr-auto hidden truncate text-xs text-muted-foreground md:block">
        <Link to={root} className="hover:text-primary">Home</Link> › <Link to={base} className="hover:text-primary">Reports</Link> › <span aria-current="page" className="text-foreground">End-of-Day Report</span>
      </nav>
      <div className="ml-auto w-full min-w-0 max-w-64">
        <NativeSelect aria-label="Choose project" value={projectId} onChange={(e) => chooseProject(e.target.value)}><option value="">All projects</option>{projectOptions}</NativeSelect>
      </div>
    </>
  )

  return (
    <div className="st-reports">
      {slot ? createPortal(bar, slot) : <div className="mb-2 flex items-center gap-3">{bar}</div>}
      <header className="mb-2.5 flex items-center gap-3">
        <span className="hidden size-11 shrink-0 place-items-center rounded-xl border-2 border-primary text-primary sm:grid"><CalendarCheck className="size-6" /></span>
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-extrabold leading-tight tracking-tight sm:text-2xl">End-of-Day Production Report</h1>
          <p className="text-xs text-muted-foreground">Daily production summary, attendance, work progress and team performance.</p>
        </div>
        {/* Below a wide screen the panel sits under the figures, so offer a way straight to it. */}
        {tab === "overview" && <Button size="sm" className="shrink-0 xl:hidden" onClick={jump}><Sparkles />Create report</Button>}
      </header>

      <ReportBanner project={projects.data?.find((p) => String(p.id) === projectId)} day={day} team={teamName} metrics={metrics.data} />

      <Tabs value={tab} onValueChange={openTab}>
        <TabsList className="flex h-auto w-full justify-start gap-1 overflow-x-auto rounded-none border-b bg-transparent p-0">
          {TABS.map(([id, label, Icon]) => (
            <TabsTrigger key={id} value={id} className="h-10 shrink-0 gap-1.5 rounded-b-none rounded-t-lg px-4 text-xs font-semibold text-muted-foreground data-[state=active]:bg-primary data-[state=active]:text-primary-foreground sm:px-5">
              <Icon className="size-4" />{label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="overview" className="mt-2.5">
          <div className="grid items-start gap-2.5 xl:grid-cols-[minmax(0,1fr)_22.5rem]">
            <div className="min-w-0 space-y-2.5">{overview}<ReportHistory base={base} limit={3} onViewAll={() => openTab("history")} />{isAdmin && <TeamReportStatusCard day={day} />}</div>
            {panel}
          </div>
        </TabsContent>
        <TabsContent value="editor">
          <div className="space-y-3">
            <WorkflowSteps current={!metrics.data ? 0 : 2} />
            <p className="text-sm text-muted-foreground">Generate a report to open it in the editor, or continue a draft.</p>
            <div className="grid items-start gap-3 lg:grid-cols-[22rem_minmax(0,1fr)]">{panel}<ReportHistory base={base} draftsOnly /></div>
          </div>
        </TabsContent>
        <TabsContent value="templates"><TemplateGallery selected={template} onSelect={(id) => { setTemplate(id); openTab("overview") }} /></TabsContent>
        <TabsContent value="history"><ReportHistory base={base} /></TabsContent>
        <TabsContent value="analytics"><ReportAnalyticsView today={today} teamId={chosenTeam} /></TabsContent>
      </Tabs>

      <Dialog open={previewing} onOpenChange={setPreviewing}>
        <DialogContent>
          <DialogHeader><DialogTitle>{chosen?.name ?? "Report preview"}</DialogTitle><DialogDescription>What the report will contain. Nothing is saved.</DialogDescription></DialogHeader>
          <ol className="list-decimal space-y-1 pl-5 text-sm">{chosen?.sections.map((s) => <li key={s}>{catalogue?.sections[s]}</li>)}</ol>
          {metrics.data?.totals && <p className="text-xs text-muted-foreground">Figures right now: {metrics.data.totals.present} of {metrics.data.totals.team_members} present, {metrics.data.totals.scenes_submitted} submitted, {metrics.data.totals.scenes_approved} approved, {metrics.data.totals.delayed_assignments} delayed.</p>}
        </DialogContent>
      </Dialog>
    </div>
  )
}
