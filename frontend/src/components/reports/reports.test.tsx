import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useState } from "react"
import { MemoryRouter } from "react-router-dom"
import { describe, expect, it } from "vitest"

import { ArtistTable } from "@/components/reports/artist-table"
import { ReportDocument, SectionEditor, sectionsValue, type SectionsValue } from "@/components/reports/sections"
import { reportState } from "@/components/reports/status"
import type { ArtistMetrics, ReportListItem, ReportSection } from "@/lib/types"

const artist = (name: string, more: Partial<ArtistMetrics> = {}) => ({
  user_id: 1, name, job_title: "Animator", attendance: "present", check_in: null, check_out: null, worked_minutes: null,
  active_assignments: 0, scenes_assigned_today: 0, scenes_submitted: 0, scenes_approved: 0, scenes_rejected: 0,
  pending_reviews: 0, delayed_assignments: 0, late_submissions: 0, reported_progress_pct: null, ...more,
}) as ArtistMetrics

const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>)

describe("artist table", () => {
  it("searches, filters and offers cards for small screens", async () => {
    wrap(<ArtistTable base="/lead" artists={[artist("Asha", { delayed_assignments: 2 }), artist("Bilal", { user_id: 2, attendance: "absent" })]} />)
    expect(within(screen.getByRole("list")).getAllByRole("listitem")).toHaveLength(2) // the mobile cards
    await userEvent.selectOptions(screen.getByLabelText("Filter by performance"), "delayed")
    expect(screen.queryByText("Bilal")).not.toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText("Filter by performance"), "")
    await userEvent.type(screen.getByLabelText("Search artists"), "zzz")
    expect(screen.getByText("No artists match.")).toBeInTheDocument()
  })

  it("says so when there is nobody", () => {
    wrap(<ArtistTable base="/admin" artists={[]} />)
    expect(screen.getByText("No artists match.")).toBeInTheDocument()
  })
})

const info: ReportSection[] = [
  { id: "summary", title: "Executive Summary", enabled: true, text: "Changed wording", note: "", editable: true, facts: [], original: "Generated wording" },
  { id: "delayed", title: "Delayed Assignments", enabled: false, text: "", note: "", editable: false, facts: ["• SC01 late"], original: "" },
]
const templates = [{ id: "risk", name: "Risk", audience: "", description: "", sections: ["delayed", "summary"] }]

function Editor() {
  const [v, setV] = useState<SectionsValue>(sectionsValue("standard", info))
  return <>
    <SectionEditor value={v} info={info} templates={templates} editable regenerating={false} onChange={setV} onRegenerate={() => {}} />
    <ReportDocument subject="S" header="D" value={v} info={info} notes="" footer="F" />
  </>
}

describe("section editor", () => {
  it("previews live, restores wording, and a template switch keeps the text", async () => {
    render(<Editor />)
    const preview = screen.getByRole("article")
    expect(within(preview).queryByText("• SC01 late")).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole("button", { name: "Restore generated wording" }))
    expect(within(preview).getByText("Generated wording")).toBeInTheDocument()

    await userEvent.type(screen.getByLabelText("Wording (you can edit this)"), " plus mine")
    await userEvent.selectOptions(screen.getByLabelText("Template"), "risk")
    expect(within(preview).getByText("• SC01 late")).toBeInTheDocument()
    expect(within(preview).getByText("Generated wording plus mine")).toBeInTheDocument()

    await userEvent.click(screen.getByRole("checkbox", { name: "Include Delayed Assignments" }))
    expect(within(preview).queryByText("• SC01 late")).not.toBeInTheDocument()
  })
})

describe("report status", () => {
  it("names each state", () => {
    const r = (p: Partial<ReportListItem>) => reportState({ status: "draft", ...p } as ReportListItem)
    expect([r({}), r({ submitted_at: "x" }), r({ status: "approved" }), r({ status: "approved", delivery_status: "pending" }), r({ status: "sent" }), r({ status: "failed" })])
      .toEqual(["Draft", "Sent to admin", "Ready", "Sending", "Sent", "Failed"])
  })
})
