import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { Report } from "@/lib/types"
import ReportDetailPage from "./report-detail"
import ReportsPage from "./reports"

vi.mock("@/lib/auth-context", () => ({
  useAuth: () => ({ user: { role: "team_lead", full_name: "Priya" }, config: { email_enabled: false } }),
  useStudioDay: () => ["2026-11-18", () => {}, "2026-11-18"],
}))
vi.mock("@/components/report-metrics", () => ({ ReportMetricsView: () => null }))
vi.mock("@/components/reports/overview", () => ({ ReportOverview: () => <div>figures</div> }))
vi.mock("@/components/reports/banner", () => ({ ReportBanner: () => null }))

const base = {
  id: 9, report_date: "2026-11-18", status: "draft", subject: "Daily report", recipients: [], ai_status: "template",
  created_by_name: "Priya", created_at: "2026-11-18T12:00:00Z", approved_at: null, sent_at: null, sent_by_name: null,
  delivery_status: null, filters: {}, ai_note: null, approved_by_name: null, gmail_message_id: null, gmail_draft_id: null,
  email_error: null, body: "SUMMARY of the day.", narrative: { summary: "x", highlights: [], concerns: [] },
  submitted_at: null, issues: null, lead_input: null,
  metrics: { report_date: "2026-11-18", as_of: "end of day", artists: [] },
} as unknown as Report

const json = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }))

let server: Report
let down: boolean
let teams: { id: number; name: string }[]
const fetchMock = vi.fn()

beforeEach(() => {
  server = base
  down = false
  teams = [{ id: 1, name: "Animation" }]
  vi.stubGlobal("fetch", fetchMock)
  fetchMock.mockImplementation((url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET"
    if (down) return json(500, { detail: "Server is restarting" })
    if (url === "/api/v1/reports/9" && method === "PATCH") {
      const sent = JSON.parse(String(init!.body))
      if (sent.body !== undefined) server = { ...server, body: sent.body, subject: sent.subject }
      if (sent.lead_input) server = { ...server, lead_input: sent.lead_input, body: `${server.body}\nLEAD NOTES BLOCK` }
      return json(200, server)
    }
    if (url === "/api/v1/reports/9") return json(200, server)
    if (url === "/api/v1/reports" && method === "POST") return json(201, server)
    if (url === "/api/v1/teams") return json(200, teams)
    if (url.startsWith("/api/v1/reports/metrics")) return json(200, base.metrics)
    return json(200, [])
  })
})
afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals() })

function open(path: string, element: React.ReactNode, route: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path={route} element={element} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  // What the 10-second timer does.
  return () => act(async () => {
    await qc.refetchQueries()
    await new Promise((done) => setTimeout(done, 30))  // let the screen update
  })
}
const openReport = () => open("/lead/reports/9", <ReportDetailPage />, "/lead/reports/:id")
const bodyBox = () => screen.findByLabelText("Body (plain text)")

describe("report screen while it refreshes", () => {
  it("a failed refresh keeps the screen and everything typed", async () => {
    const refresh = openReport()
    await userEvent.type(await bodyBox(), " My words.")
    await userEvent.type(screen.getByLabelText("Blockers / issues"), "Farm down")

    down = true
    await refresh()

    expect(await screen.findByText(/Could not refresh/)).toBeInTheDocument()
    expect(screen.getByLabelText("Body (plain text)")).toHaveValue("SUMMARY of the day. My words.")
    expect(screen.getByLabelText("Blockers / issues")).toHaveValue("Farm down")
  })

  it("new server data does not replace text being typed", async () => {
    const refresh = openReport()
    await userEvent.type(await bodyBox(), " My words.")
    await userEvent.type(screen.getByLabelText("Blockers / issues"), "Farm down")

    server = { ...server, body: "Changed by the admin.", lead_input: { blockers: "Other", tomorrow_plan: "", artist_remarks: {}, links: [] } }
    await refresh()

    expect(await screen.findByText(/changed somewhere else/)).toBeInTheDocument()
    expect(screen.getByLabelText("Body (plain text)")).toHaveValue("SUMMARY of the day. My words.")
    expect(screen.getByLabelText("Blockers / issues")).toHaveValue("Farm down")

    await userEvent.click(screen.getByRole("button", { name: "Discard my changes" }))
    expect(screen.getByLabelText("Body (plain text)")).toHaveValue("Changed by the admin.")
  })

  it("fields nobody is editing still follow the server", async () => {
    const refresh = openReport()
    await bodyBox()
    server = { ...server, body: "Newer text.", lead_input: { blockers: "Newer note", tomorrow_plan: "", artist_remarks: {}, links: [] } }
    await refresh()
    await waitFor(() => expect(screen.getByLabelText("Body (plain text)")).toHaveValue("Newer text."))
    expect(screen.getByLabelText("Blockers / issues")).toHaveValue("Newer note")
  })

  it("saving notes brings the notes block into the edited text", async () => {
    openReport()
    await userEvent.type(await bodyBox(), " My words.")
    await userEvent.type(screen.getByLabelText("Blockers / issues"), "Farm down")
    await userEvent.click(screen.getByRole("button", { name: "Save notes" }))
    await waitFor(() => expect(screen.getByLabelText("Body (plain text)")).toHaveValue("SUMMARY of the day. My words.\nLEAD NOTES BLOCK"))
    expect(screen.queryByText(/changed somewhere else/)).not.toBeInTheDocument()
  })

  it("if the report is sent while the lead types, the unsent text stays and is marked as not sent", async () => {
    const refresh = openReport()
    await userEvent.type(await bodyBox(), " Late words.")
    await userEvent.type(screen.getByLabelText("Blockers / issues"), "Late note")

    server = { ...server, submitted_at: "2026-11-18T13:30:00Z" }
    await refresh()

    expect(await screen.findByText(/were not included/)).toBeInTheDocument()
    expect(screen.getByLabelText("Body (plain text)")).toHaveValue("SUMMARY of the day. Late words.")
    expect(screen.getByLabelText("Body (plain text)")).toBeDisabled()
    expect(screen.getByLabelText("Blockers / issues")).toHaveValue("Late note")
    expect(screen.queryByRole("button", { name: "Save draft" })).not.toBeInTheDocument()
  })
})

describe("unsent input on the report screen", () => {
  it("issues typed but not sent are marked as not included", async () => {
    const refresh = openReport()
    await bodyBox()
    await userEvent.type(screen.getByLabelText("Issues / remarks (optional)"), "Late issue")
    server = { ...server, submitted_at: "2026-11-18T13:30:00Z", issues: "[Auto-dispatched]" }
    await refresh()
    expect(await screen.findByText(/were not included/)).toBeInTheDocument()
    expect(screen.getByLabelText("Issues / remarks (optional)")).toHaveValue("Late issue")
    await userEvent.click(screen.getByRole("button", { name: "Discard my changes" }))
    expect(screen.getByLabelText("Issues / remarks (optional)")).toHaveValue("[Auto-dispatched]")
  })

  it("cannot be sent to the admin while notes are unsaved", async () => {
    openReport()
    await bodyBox()
    await userEvent.type(screen.getByLabelText("Blockers / issues"), "Farm down")
    expect(screen.getByRole("button", { name: /Send to admin/ })).toBeDisabled()
    await userEvent.click(screen.getByRole("button", { name: "Save notes" }))
    await waitFor(() => expect(screen.getByRole("button", { name: /Send to admin/ })).toBeEnabled())
  })

  it("typing while notes are saving raises no false warning", async () => {
    openReport()
    await bodyBox()
    const answer = fetchMock.getMockImplementation()!
    let release = () => {}
    fetchMock.mockImplementation((url: string, init?: RequestInit) =>
      init?.method === "PATCH" ? new Promise((done) => { release = () => done(answer(url, init)) }) : answer(url, init))
    await userEvent.type(screen.getByLabelText("Blockers / issues"), "Farm down")
    await userEvent.click(screen.getByRole("button", { name: "Save notes" }))
    await userEvent.type(screen.getByLabelText("Blockers / issues"), " again")
    await act(async () => { release(); await new Promise((done) => setTimeout(done, 50)) })
    expect(screen.queryByText(/Newer notes/)).not.toBeInTheDocument()
    expect(screen.getByLabelText("Blockers / issues")).toHaveValue("Farm down again")
  })
})

describe("reports page for a lead with two teams", () => {
  it("asks which team and generates for that one", async () => {
    teams = [{ id: 1, name: "Animation" }, { id: 2, name: "Compositing" }]
    open("/lead/reports", <ReportsPage />, "/lead/reports")
    const picker = await screen.findByLabelText("Team")
    const generate = screen.getByRole("button", { name: /Generate report/ })
    expect(generate).toBeDisabled()

    await userEvent.selectOptions(picker, "2")
    await userEvent.click(generate)

    await waitFor(() => expect(fetchMock.mock.calls.some(([, i]) => i?.method === "POST")).toBe(true))
    const post = fetchMock.mock.calls.find(([, i]) => i?.method === "POST")!
    expect(JSON.parse(String(post[1].body)).team_id).toBe(2)
  })

  it("keeps the figures on screen when a refresh fails", async () => {
    const refresh = open("/lead/reports", <ReportsPage />, "/lead/reports")
    await screen.findByText("figures")
    down = true
    await refresh()
    expect(screen.getByText("figures")).toBeInTheDocument()
  })
})
