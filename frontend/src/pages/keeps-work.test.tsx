/** A failed or slow load must not look like "nothing there", and must not throw away what was typed. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { EpisodeManager } from "@/components/episode-manager"
import type { ProjectDetail } from "@/lib/types"
import ReviewsPage from "./reviews"
import SubmitWorkPage from "./submit-work"

vi.mock("@/lib/auth-context", () => ({
  useAuth: () => ({ user: { id: 7, role: "artist" }, config: { studio_today: "2026-12-22", eod_deadline_hour: 19, max_upload_mb: 25 } }),
}))

const submission = {
  id: 3, assignment_id: 5, assignment_title: "Rooftop", project_id: 1, project_title: "Neon", project_code: "NEON",
  artist_id: 7, artist_name: "Sara", revision_number: 1, is_resubmission: false, submitted_at: "2026-12-22T10:00:00Z",
  submission_date: "2026-12-22", is_late: false, deadline: "2026-12-22T13:30:00Z", scenes_completed_count: 0,
  work_description: "done", output_links: [], comments: null, status: "pending_review", deliverables: [],
  attachments: [], reviews: [],
}
const task = (id: number, title: string) => ({
  id, title, project_code: "NEON", project_title: "Neon", episode_number: null, deadline: "2026-12-23T13:30:00Z",
  expected_deliverables: null, scenes: [], assignees: [{ user_id: 7, status: "assigned", scene_states: {} }],
})
const scene = { id: 1, episode_id: 10, scene_number: 1, label: "SC01", title: "One", description: null,
  status: "not_started", duration_sec: null, reference_links: [], characters: [] }
const project = { id: 1, code: "NEON", title: "Neon", status: "active", can_manage: true,
  episodes: [{ id: 10, episode_number: 1, title: "Pilot", description: null, status: "not_started", scenes: [scene] }],
} as unknown as ProjectDetail

const json = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }))

let down: string
const fetchMock = vi.fn()
beforeEach(() => {
  down = ""
  vi.stubGlobal("fetch", fetchMock)
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} })
  fetchMock.mockImplementation((url: string) => {
    if (down && url.startsWith(down)) return json(500, { detail: "Server is restarting" })
    if (url.startsWith("/api/v1/submissions")) return json(200, [submission])
    if (url.startsWith("/api/v1/assignments")) return json(200, [task(5, "Rooftop"), task(6, "Harbour")])
    return json(200, [])
  })
})
afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals() })

function show(element: React.ReactNode, path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[path]}>{element}</MemoryRouter></QueryClientProvider>)
  return qc
}

describe("loading errors and typed work", () => {
  it("keeps review feedback when a background refresh fails", async () => {
    const qc = show(<ReviewsPage />)
    await userEvent.type(await screen.findByRole("textbox"), "Fix the flicker")
    down = "/api/v1/submissions"
    await act(() => qc.refetchQueries())
    await new Promise((r) => setTimeout(r, 30))
    expect(screen.getByRole("textbox")).toHaveValue("Fix the flicker")
  })

  it("does not say there is nothing to submit when assignments could not be loaded", async () => {
    down = "/api/v1/assignments"
    show(<SubmitWorkPage />)
    expect(await screen.findByText("Server is restarting")).toBeInTheDocument()
    expect(screen.queryByText("Nothing to submit")).not.toBeInTheDocument()
  })

  it("starts a clean draft when another assignment is chosen", async () => {
    const user = userEvent.setup()
    show(<SubmitWorkPage />, "/?assignment=5")
    await user.type(await screen.findByLabelText("Work description"), "Rooftop renders")
    await user.type(screen.getByRole("textbox", { name: "Link 1" }), "https://drive.example/rooftop")
    await user.selectOptions(screen.getByLabelText("Assignment"), "6")
    expect(screen.getByLabelText("Work description")).toHaveValue("")
    expect(screen.getByRole("textbox", { name: "Link 1" })).toHaveValue("")
  })

  it("does not say a scene has nobody when assignments could not be loaded", async () => {
    down = "/api/v1/assignments"
    show(<EpisodeManager project={project} />)
    expect(await screen.findByText("Couldn't load")).toBeInTheDocument()
    expect(screen.queryByText("Nobody yet")).not.toBeInTheDocument()
  })
})
