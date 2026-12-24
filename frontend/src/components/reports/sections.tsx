import { useState } from "react"
import { ArrowDown, ArrowUp, RotateCcw, Sparkles } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Checkbox, Field, NativeSelect, Textarea } from "@/components/ui/form-controls"
import type { ReportSection, ReportSectionDraft, ReportTemplate } from "@/lib/types"
import { cn } from "@/lib/utils"

export interface SectionsValue { template: string; sections: ReportSectionDraft[] }

export const sectionsValue = (template: string, sections: ReportSection[]): SectionsValue =>
  ({ template, sections: sections.map(({ id, enabled, text, note }) => ({ id, enabled, text, note })) })

/** Left panel of the editor: which sections, in what order, and the wording of each. */
export function SectionEditor({ value, info, templates, editable, regenerating, onChange, onRegenerate }: {
  value: SectionsValue; info: ReportSection[]; templates: ReportTemplate[]; editable: boolean; regenerating: boolean
  onChange: (v: SectionsValue) => void; onRegenerate: () => void
}) {
  const [active, setActive] = useState(value.sections[0]?.id ?? "")
  const meta = (id: string) => info.find((s) => s.id === id)
  const current = value.sections.find((s) => s.id === active) ?? value.sections[0]
  const set = (id: string, patch: Partial<ReportSectionDraft>) =>
    onChange({ ...value, sections: value.sections.map((s) => (s.id === id ? { ...s, ...patch } : s)) })
  const move = (i: number, by: number) => {
    const next = [...value.sections]
    ;[next[i], next[i + by]] = [next[i + by], next[i]]
    onChange({ ...value, sections: next })
  }
  const apply = (id: string) => {
    const wanted = templates.find((t) => t.id === id)?.sections ?? []
    const rank = (s: ReportSectionDraft) => (wanted.includes(s.id) ? wanted.indexOf(s.id) : wanted.length)
    onChange({ template: id, sections: value.sections.map((s) => ({ ...s, enabled: wanted.includes(s.id) })).sort((a, b) => rank(a) - rank(b)) })
  }
  const original = meta(current?.id)?.original ?? ""

  return (
    <div className="space-y-3">
      <Field label="Template" htmlFor="sec-template">
        <NativeSelect id="sec-template" value={value.template} disabled={!editable || value.template === "client"} onChange={(e) => apply(e.target.value)}>
          {templates.filter((t) => value.template === "client" || t.id !== "client").map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </NativeSelect>
      </Field>
      <p className="text-[11px] text-muted-foreground">Changing the template only switches sections on and off. Your text is kept.</p>

      <ul aria-label="Report sections" className="max-h-72 space-y-1 overflow-y-auto">
        {value.sections.map((s, i) => (
          <li key={s.id} className={cn("flex items-center gap-1 rounded-md border pl-2", s.id === current?.id ? "border-primary bg-primary/5" : "border-transparent hover:bg-muted")}>
            <Checkbox aria-label={`Include ${meta(s.id)?.title}`} checked={s.enabled} disabled={!editable} onCheckedChange={(c) => set(s.id, { enabled: !!c })} />
            <button type="button" aria-pressed={s.id === current?.id} onClick={() => setActive(s.id)} className={cn("min-h-9 flex-1 cursor-pointer truncate px-1 text-left text-xs font-medium", !s.enabled && "text-muted-foreground")}>{meta(s.id)?.title}</button>
            <Button variant="ghost" size="sm" className="size-8 p-0" aria-label={`Move ${meta(s.id)?.title} up`} disabled={!editable || i === 0} onClick={() => move(i, -1)}><ArrowUp className="size-3.5" /></Button>
            <Button variant="ghost" size="sm" className="size-8 p-0" aria-label={`Move ${meta(s.id)?.title} down`} disabled={!editable || i === value.sections.length - 1} onClick={() => move(i, 1)}><ArrowDown className="size-3.5" /></Button>
          </li>
        ))}
      </ul>

      {current && (
        <div className="space-y-3 rounded-lg border p-3">
          <p className="text-sm font-semibold">{meta(current.id)?.title}</p>
          {meta(current.id)?.editable && (
            <Field label="Wording (you can edit this)" htmlFor="sec-text">
              <Textarea id="sec-text" rows={5} maxLength={5000} disabled={!editable} value={current.text} onChange={(e) => set(current.id, { text: e.target.value })} />
            </Field>
          )}
          {meta(current.id)?.editable && original !== current.text && editable && (
            <Button variant="outline" size="sm" onClick={() => set(current.id, { text: original })}><RotateCcw />Restore generated wording</Button>
          )}
          {!!meta(current.id)?.facts.length && (
            <div className="rounded-md bg-muted/60 p-2 text-[11px]">
              <p className="mb-1 font-semibold">From the records (locked)</p>
              {meta(current.id)!.facts.map((f, i) => <p key={i}>{f}</p>)}
            </div>
          )}
          <Field label="Added note" htmlFor="sec-note">
            <Textarea id="sec-note" rows={2} maxLength={5000} disabled={!editable} value={current.note} onChange={(e) => set(current.id, { note: e.target.value })} />
          </Field>
        </div>
      )}
      {editable && <Button variant="outline" size="sm" loading={regenerating} onClick={onRegenerate}><Sparkles />Regenerate wording</Button>}
    </div>
  )
}

/** The document itself, as it reads and prints. Figures come from the stored snapshot. */
export function ReportDocument({ subject, header, value, info, notes, footer }: {
  subject: string; header: string; value: SectionsValue; info: ReportSection[]; notes: string; footer: string
}) {
  const meta = (id: string) => info.find((s) => s.id === id)
  return (
    <article className="st-print rounded-lg border bg-card p-4 text-sm sm:p-6">
      <header className="border-b-2 border-primary pb-3">
        <h2 className="text-lg font-bold">{subject}</h2>
        <p className="whitespace-pre-wrap text-xs text-muted-foreground">{header}</p>
      </header>
      {value.sections.filter((s) => s.enabled && (s.text.trim() || s.note.trim() || meta(s.id)?.facts.length)).map((s) => (
        <section key={s.id} className="mt-4 break-inside-avoid">
          <h3 className="text-sm font-bold text-primary">{meta(s.id)?.title}</h3>
          {s.text.trim() && <p className="mt-1 whitespace-pre-wrap">{s.text}</p>}
          {!!meta(s.id)?.facts.length && <ul className="mt-1 space-y-0.5 text-xs">{meta(s.id)!.facts.map((f, i) => <li key={i}>{f}</li>)}</ul>}
          {s.note.trim() && <p className="mt-1 whitespace-pre-wrap">{s.note}</p>}
        </section>
      ))}
      {notes && <pre className="mt-4 whitespace-pre-wrap font-sans text-xs">{notes}</pre>}
      <footer className="mt-4 border-t pt-2 text-[11px] text-muted-foreground">{footer}</footer>
    </article>
  )
}
