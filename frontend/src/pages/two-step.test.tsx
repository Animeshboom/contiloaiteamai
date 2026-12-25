import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { Role } from "@/lib/types"
import TwoStepPage from "./two-step"

/** Setup with Supabase sign-in: nothing is offered that cannot be saved, and nothing unsaved counts as done. */
const mfa = vi.hoisted(() => ({
  supabaseHasAal2: vi.fn(() => Promise.resolve(false)),
  supabaseHasFactor: vi.fn(() => Promise.resolve(false)),
  supabaseEnroll: vi.fn(() => Promise.resolve({ factorId: "f1", qrCode: "data:,", secret: "ABCD" })),
  supabaseConfirmEnroll: vi.fn(() => Promise.resolve("aal2")),
  supabaseVerifyCode: vi.fn(() => Promise.resolve("aal2")),
  endOtherSessions: vi.fn(),
}))
const auth = vi.hoisted(() => ({ role: "artist" as Role, refreshUser: vi.fn(() => Promise.resolve({})), setToken: vi.fn() }))
vi.mock("@/lib/mfa", () => mfa)
vi.mock("@/lib/supabase", () => ({ usesSupabase: true, supabase: null, loginEmail: (s: string) => s }))
vi.mock("@/lib/auth-context", async (original) => ({
  ...await original<typeof import("@/lib/auth-context")>(),
  useAuth: () => ({ user: { id: 1, role: auth.role }, logout: vi.fn(), setToken: auth.setToken, refreshUser: auth.refreshUser, mfaSetupRequired: false }),
}))

const json = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }))
const ROLES: Role[] = ["admin", "team_lead", "artist"]
const CODE = "Enter the 6-digit code from your authenticator app"
const fetchMock = vi.fn()

function server(available: boolean, save: () => Promise<Response> = () => json(200, {})) {
  fetchMock.mockImplementation((url: string, init?: RequestInit) => {
    if (url === "/api/v1/security/two-step") return init?.method === "PUT" ? save() : json(200, { available, enabled: false })
    return json(200, {})
  })
}
const page = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/two-step"]}>
      <Routes>
        <Route path="/two-step" element={<TwoStepPage />} />
        <Route path="*" element={<p>Workspace</p>} />
      </Routes>
    </MemoryRouter>
  </QueryClientProvider>,
)
const enrol = async () => {
  await userEvent.type(await screen.findByLabelText(CODE), "123456")
  await userEvent.click(screen.getByRole("button", { name: "Turn on two-step login" }))
}
const saves = () => fetchMock.mock.calls.filter(([, i]) => i?.method === "PUT")

describe("two-step setup with Supabase", () => {
  beforeEach(() => vi.stubGlobal("fetch", fetchMock))
  afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals(); vi.clearAllMocks() })

  it.each<Role>(["team_lead", "artist"])("offers a %s nothing while the database update is pending", async (role) => {
    auth.role = role
    server(false)
    page()
    expect(await screen.findByText(/database update is pending/)).toBeInTheDocument()
    expect(mfa.supabaseEnroll).not.toHaveBeenCalled()
  })

  it("still lets an admin set up before the database update, with nothing to save", async () => {
    auth.role = "admin"
    server(false)
    page()
    await enrol()
    expect(await screen.findByText("Workspace")).toBeInTheDocument()
    expect(saves()).toHaveLength(0)
  })

  it.each(ROLES)("reports a %s as done only after the setting is saved", async (role) => {
    auth.role = role
    server(true)
    page()
    await enrol()
    expect(await screen.findByText("Workspace")).toBeInTheDocument()
    expect(saves()).toHaveLength(1)
    expect(mfa.endOtherSessions).toHaveBeenCalledTimes(role === "artist" ? 1 : 0)
  })

  it.each(ROLES)("does not report success to a %s when saving fails, and can retry", async (role) => {
    auth.role = role
    let fail = true
    server(true, () => (fail ? json(500, { detail: "nope" }) : json(200, {})))
    page()
    await enrol()
    expect(await screen.findByRole("alert")).toHaveTextContent("not on yet")
    expect(screen.queryByText("Workspace")).not.toBeInTheDocument()
    expect(screen.queryByText("Two-step login is on for this account.")).not.toBeInTheDocument()
    expect(auth.refreshUser).not.toHaveBeenCalled()
    fail = false
    await userEvent.click(screen.getByRole("button", { name: "Turn it on" }))
    await waitFor(() => expect(screen.getByText("Workspace")).toBeInTheDocument())
  })

  it("does not call an unsaved setting done when the page is opened again", async () => {
    auth.role = "artist"
    mfa.supabaseHasAal2.mockResolvedValueOnce(true)
    server(true)
    page()
    expect(await screen.findByText("not turned on yet")).toBeInTheDocument()
  })
})
