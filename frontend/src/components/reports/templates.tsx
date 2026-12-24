import { useState } from "react"
import { BarChart3, Check, FileText, ShieldAlert, SlidersHorizontal, Briefcase, Users, UsersRound } from "lucide-react"

import { LoadingRows } from "@/components/common"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useReportTemplates } from "@/lib/report-queries"
import type { ReportTemplate } from "@/lib/types"
import { cn } from "@/lib/utils"

export const TEMPLATE_ICONS: Record<string, typeof FileText> = {
  standard: FileText, executive: BarChart3, department: UsersRound, client: Briefcase, risk: ShieldAlert, attendance: Users, custom: SlidersHorizontal,
}

export function TemplateGallery({ selected, onSelect }: { selected: string; onSelect: (id: string) => void }) {
  const q = useReportTemplates()
  const [preview, setPreview] = useState<ReportTemplate | null>(null)
  if (!q.data?.templates) return <LoadingRows rows={3} />
  const names = q.data.sections
  return (
    <div className="rp-in">
      <p className="mb-3 text-sm text-muted-foreground">Built-in templates. Choosing one here applies to the next report you generate; saved reports are not changed.</p>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {q.data.templates.map((t) => {
          const Icon = TEMPLATE_ICONS[t.id] ?? FileText
          const on = selected === t.id
          return (
            <article key={t.id} className={cn("rp-card rp-lift flex flex-col p-4", on && "!border-primary ring-1 ring-primary")}>
              <div className="flex items-start justify-between gap-2">
                <span className="grid size-10 place-items-center rounded-lg bg-primary/10 text-primary"><Icon className="size-5" /></span>
                {on && <span className="inline-flex items-center gap-1 text-xs font-medium text-primary"><Check className="size-3.5" />Selected</span>}
              </div>
              <h3 className="mt-3 text-sm font-semibold">{t.name}</h3>
              <p className="mt-1 text-xs text-muted-foreground">{t.description}</p>
              <p className="mt-2 text-xs"><span className="text-muted-foreground">For: </span>{t.audience}</p>
              <p className="mt-2 flex-1 text-[11px] text-muted-foreground">{t.sections.map((s) => names[s]).join(", ")}</p>
              <div className="mt-3 flex gap-2">
                <Button size="sm" variant="outline" onClick={() => setPreview(t)}>Preview</Button>
                <Button size="sm" onClick={() => onSelect(t.id)} aria-label={`Use ${t.name}`}>Use template</Button>
              </div>
            </article>
          )
        })}
      </div>
      <Dialog open={!!preview} onOpenChange={(o) => !o && setPreview(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>{preview?.name}</DialogTitle><DialogDescription>{preview?.description} For: {preview?.audience}.</DialogDescription></DialogHeader>
          <ol className="list-decimal space-y-1 pl-5 text-sm">{preview?.sections.map((s) => <li key={s}>{names[s]}</li>)}</ol>
          <Button onClick={() => { onSelect(preview!.id); setPreview(null) }}>Use template</Button>
        </DialogContent>
      </Dialog>
    </div>
  )
}
