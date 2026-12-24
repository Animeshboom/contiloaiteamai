import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { ProjectDetail } from "@/lib/types"
import { EpisodeManager } from "./episode-manager"

vi.mock("@/lib/auth-context", () => ({ useAuth: () => ({ config: { studio_today: "2026-12-22", eod_deadline_hour: 19 } }) }))

const scene = (id: number) => ({
  id, episode_id: 10, scene_number: id, label: `SC0${id}`, title: `Scene 0${id}`, description: null,
  status: "not_started", duration_sec: null, reference_links: [], characters: [],
})
const project = {
  id: 1, code: "NEON-01", title: "Neon Monsoon", status: "active", can_manage: true,
  episodes: [{ id: 10, episode_number: 1, title: "Pilot", description: null, status: "not_started", scenes: [scene(1), scene(2), scene(3)] }],
} as unknown as ProjectDetail

const assignments = [{ id: 5, scenes: [{ id: 3 }], assignees: [{ user_id: 7, full_name: "Sara Okafor", status: "assigned" }] }]

const json = (body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }))

describe("EpisodeManager assigning", () => {
  const fetchMock = vi.fn()
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock)
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} })  // not in jsdom
    fetchMock.mockImplementation((url: string) => {
      if (url.startsWith("/api/v1/assignments")) return json(assignments)
      if (url.startsWith("/api/v1/projects/1")) return json(project)
      if (url.startsWith("/api/v1/projects")) return json([project])
      return json([])
    })
  })
  afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals() })

  const show = () => render(
    <QueryClientProvider client={new QueryClient()}><EpisodeManager project={project} /></QueryClientProvider>,
  )

  it("shows who has each scene", async () => {
    show()
    const row = (await screen.findByText("Sara Okafor")).closest("tr")!
    expect(within(row).getByText("SC03")).toBeInTheDocument()
  })

  it("opens the assignment form with the ticked scenes", async () => {
    const user = userEvent.setup()
    show()
    expect(screen.getByRole("button", { name: /assign scenes/i })).toBeDisabled()

    await user.click(screen.getByRole("checkbox", { name: "Select SC01" }))
    await user.click(screen.getByRole("checkbox", { name: "Select SC02" }))
    await user.click(screen.getByRole("button", { name: "Assign 2 scenes" }))

    const dialog = await screen.findByRole("dialog")
    expect(await within(dialog).findByText("Scenes (2 selected)")).toBeInTheDocument()
    expect(within(dialog).getByRole("button", { name: "SC01" })).toHaveAttribute("aria-pressed", "true")
    expect(within(dialog).getByRole("button", { name: "SC03" })).toHaveAttribute("aria-pressed", "false")
  })
})
