import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { ProjectDetail } from "@/lib/types"
import { AvatarDialog } from "./avatar-dialog"
import { EpisodeManager } from "./episode-manager"
import { ProjectHero } from "./project-banner"

vi.mock("@/lib/auth-context", () => ({
  useAuth: () => ({ user: { id: 7, full_name: "Sara Okafor", role: "artist" }, config: {} }),
}))

const scene = (id: number, title: string, status = "not_started") => ({
  id, episode_id: 10, scene_number: id, label: `SC0${id}`, title, description: null, status,
  duration_sec: 60, reference_links: [], characters: [],
})
const project = (over: Partial<ProjectDetail> = {}) => ({
  id: 1, code: "NEON-01", title: "Neon Monsoon", status: "active", project_type: "series", can_manage: true,
  team_name: "Animation", episode_count: 2, scene_count: 3, banner_version: null,
  episodes: [
    { id: 10, episode_number: 1, title: "Pilot", description: null, status: "not_started",
      scenes: [scene(1, "Market"), scene(2, "Alley", "approved")] },
    { id: 11, episode_number: 2, title: "Flood", description: null, status: "not_started", scenes: [scene(3, "Rooftop")] },
  ],
  ...over,
}) as unknown as ProjectDetail

const json = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }))
const profile = { available: true, default_seed: "st-abc", avatar: null }

const fetchMock = vi.fn()
beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock)
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} })
  fetchMock.mockImplementation((url: string) => (url.startsWith("/api/v1/profile/avatar") ? json(profile) : json([])))
})
afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals() })

const show = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>)

describe("episode workspace", () => {
  it("finds a scene in a closed episode and hides the others", async () => {
    const user = userEvent.setup()
    show(<EpisodeManager project={project()} />)
    expect(screen.queryByText("Rooftop")).not.toBeInTheDocument()
    await user.type(screen.getByRole("searchbox", { name: "Search scenes" }), "roof")
    expect(screen.getByText("Rooftop")).toBeInTheDocument()
    expect(screen.queryByText("Market")).not.toBeInTheDocument()
  })

  it("filters by status", async () => {
    const user = userEvent.setup()
    show(<EpisodeManager project={project()} />)
    await user.selectOptions(screen.getByRole("combobox", { name: "Filter by status" }), "approved")
    expect(screen.getByText("Alley")).toBeInTheDocument()
    expect(screen.queryByText("Market")).not.toBeInTheDocument()
  })

  it("keeps the episode and scene actions for managers only", () => {
    const { unmount } = show(<EpisodeManager project={project()} />)
    for (const name of ["Add episode", "Edit episode 1", "Delete episode 1", "Edit SC01", "Delete SC01", "View SC01"])
      expect(screen.getByRole("button", { name })).toBeInTheDocument()
    unmount()
    show(<EpisodeManager project={project({ can_manage: false })} />)
    expect(screen.getByRole("button", { name: "View SC01" })).toBeInTheDocument()
    for (const name of ["Add episode", "Edit episode 1", "Edit SC01", "Delete SC01"])
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument()
  })
})

describe("project banner", () => {
  it("offers banner editing only to people who manage the project", () => {
    const { unmount } = show(<ProjectHero project={project()} />)
    expect(screen.getByRole("button", { name: "Add banner" })).toBeInTheDocument()
    unmount()
    show(<ProjectHero project={project({ can_manage: false })} />)
    expect(screen.getByRole("heading", { name: "Neon Monsoon" })).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /banner/i })).not.toBeInTheDocument()
  })

  it("refuses a file of the wrong type before uploading", async () => {
    const user = userEvent.setup({ applyAccept: false })
    show(<ProjectHero project={project()} />)
    await user.click(screen.getByRole("button", { name: "Add banner" }))
    await user.upload(screen.getByLabelText("Banner image"), new File(["x"], "a.gif", { type: "image/gif" }))
    expect(await screen.findByRole("alert")).toHaveTextContent("JPEG, PNG or WebP")
    expect(fetchMock).not.toHaveBeenCalledWith(expect.stringContaining("banner"), expect.anything())
  })
})

describe("avatar dialog", () => {
  it("previews choices, randomizes and saves the chosen seed", async () => {
    const user = userEvent.setup()
    show(<AvatarDialog open onOpenChange={() => {}} />)
    const first = await screen.findAllByRole("radio")
    expect(first).toHaveLength(8)
    const before = first.map((r) => r.getAttribute("value"))
    expect(before[0]).toBe("st-abc")
    await user.click(screen.getByRole("button", { name: "Randomize" }))
    const after = screen.getAllByRole("radio").map((r) => r.getAttribute("value"))
    expect(after).not.toEqual(before)
    await user.click(screen.getAllByRole("radio")[2])
    await user.click(screen.getByRole("button", { name: "Save avatar" }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/api/v1/profile/avatar",
      expect.objectContaining({ method: "PUT", body: JSON.stringify({ style: "jonna-kids", seed: after[2] }) })))
  })
})
