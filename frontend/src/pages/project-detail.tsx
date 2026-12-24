import { useState } from "react"
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom"
import { ArrowLeft, ClipboardList, Pencil, Trash2 } from "lucide-react"

import { ErrorState, LoadingRows, PageHeader } from "@/components/common"
import { EpisodeManager } from "@/components/episode-manager"
import { ProjectHero, WorkspaceSkeleton } from "@/components/project-banner"
import { ProjectFormDialog } from "@/components/project-form"
import { Button } from "@/components/ui/button"
import { ConfirmDialog } from "@/components/ui/dialog"
import { EmptyState } from "@/components/common"
import { NativeSelect } from "@/components/ui/form-controls"
import { api } from "@/lib/api"
import { useAuth } from "@/lib/auth-context"
import { useAction, useProject, useProjects } from "@/lib/queries"
import type { ProjectDetail } from "@/lib/types"

function ProjectSummary({ project: p, base }: { project: ProjectDetail; base: string }) {
  const navigate = useNavigate()
  const { user } = useAuth()
  const [editing, setEditing] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const del = useAction(() => api.del(`/projects/${p.id}`), {
    success: "Project deleted", invalidate: [["projects"], ["dashboard"]], onSuccess: () => navigate(`${base}/projects`),
  })
  return (
    <>
      <ProjectHero project={p} actions={p.can_manage && (
        <>
          {user?.role === "team_lead" && (
            <Button variant="outline" size="sm" asChild><Link to={`/lead/assignments?new=1`}><ClipboardList />Assign work</Link></Button>
          )}
          <Button variant="outline" size="sm" onClick={() => setEditing(true)}><Pencil />Edit project</Button>
          <Button variant="ghost" size="sm" aria-label="Delete project" className="text-destructive hover:text-destructive" onClick={() => setDeleting(true)}><Trash2 /></Button>
        </>
      )} />
      {editing && <ProjectFormDialog open project={p} onOpenChange={setEditing} />}
      <ConfirmDialog open={deleting} onOpenChange={setDeleting} destructive loading={del.isPending} confirmLabel="Delete project"
        title={`Delete ${p.title}?`} description="The project will be archived and hidden. Assignment history is preserved in the database."
        onConfirm={() => del.mutate(undefined)} />
    </>
  )
}

export default function ProjectDetailPage() {
  const { id } = useParams()
  const { user } = useAuth()
  const base = user?.role === "admin" ? "/admin" : "/lead"
  const { data, isLoading, error, refetch } = useProject(Number(id))
  return (
    <>
      <Button variant="ghost" size="sm" asChild className="-ml-2 mb-3"><Link to={`${base}/projects`}><ArrowLeft />All projects</Link></Button>
      {error && !data ? <ErrorState error={error} onRetry={refetch} /> : isLoading || !data ? <WorkspaceSkeleton /> : (
        <>
          <ProjectSummary project={data} base={base} />
          <EpisodeManager project={data} />
        </>
      )}
    </>
  )
}

/** Lead "Episodes & Scenes" page: pick a project, manage its breakdown. */
export function EpisodesScenesPage() {
  const projects = useProjects()
  const [params, setParams] = useSearchParams()
  const manageable = (projects.data ?? []).filter((p) => p.can_manage)
  const selectedId = Number(params.get("project")) || manageable[0]?.id
  const project = useProject(selectedId)

  return (
    <>
      <PageHeader
        title="Episodes & scenes"
        description="Break productions down into episodes and scenes for assignment."
        actions={manageable.length > 0 && (
          <NativeSelect className="w-72 max-w-full" value={selectedId ?? ""} onChange={(e) => setParams({ project: e.target.value })} aria-label="Project">
            {manageable.map((p) => <option key={p.id} value={p.id}>{p.code} — {p.title}</option>)}
          </NativeSelect>
        )}
      />
      {projects.isLoading ? <LoadingRows /> : manageable.length === 0 ? (
        <EmptyState title="No projects you can manage" description="Create a project for your team first."
          action={<Button asChild size="sm"><Link to="/lead/projects">Go to projects</Link></Button>} />
      ) : project.error && !project.data ? <ErrorState error={project.error} onRetry={project.refetch} /> : !project.data ? <WorkspaceSkeleton /> : (
        <div key={project.data.id}>
          <ProjectHero project={project.data} />
          <EpisodeManager project={project.data} />
        </div>
      )}
    </>
  )
}
