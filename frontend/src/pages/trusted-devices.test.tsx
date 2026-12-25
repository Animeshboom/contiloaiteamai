import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { StepUpDialog } from "@/components/step-up-dialog"
import { TrustedDevicesCard } from "@/components/trusted-devices"
import { api, auth } from "@/lib/api"
import { AuthProvider, useAuth } from "@/lib/auth-context"
import TwoStepPage from "./two-step"

const REMEMBER = "Remember this device for 7 days"
const CODE = "Enter the 6-digit code from your authenticator app"
const admin = { id: 1, role: "admin", full_name: "Admin One", email: "admin@studio.test", team: null, mfa_enabled: true }
const config = { studio_today: "2026-11-20", studio_timezone: "Asia/Kolkata" }

const json = (status: number, body: unknown) =>
  Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }))
const fetchMock = vi.fn()
const calls = (method: string, url: string) => fetchMock.mock.calls.filter(([u, i]) => u === url && i?.method === method)

const wrap = (ui: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/x"]}>
      <AuthProvider>
        <Routes>
          <Route path="/admin" element={<div>Admin workspace</div>} />
          <Route path="*" element={ui} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>
  </QueryClientProvider>
)

beforeEach(() => { vi.stubGlobal("fetch", fetchMock); auth.set("tok") })
afterEach(() => { fetchMock.mockReset(); vi.unstubAllGlobals(); auth.set(null) })

describe("trusted devices", () => {
  const base = (url: string) => {
    if (url === "/api/v1/auth/me") return json(200, admin)
    if (url === "/api/v1/meta/config") return json(200, config)
    if (url === "/api/v1/security/two-step") return json(200, { available: true, enabled: true })
    return null
  }

  it.each([[true, 1], [false, 0]])("sign-in code step remembers the device only when ticked (%s)", async (remember, expected) => {
    auth.set(null)
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/api/v1/auth/login/mfa") return json(200, { access_token: "aal2" })
      if (url === "/api/v1/auth/trusted-devices" && init?.method === "POST") return json(201, {})
      return base(url) ?? json(404, {})
    })
    function Harness() {
      const { completeMfa, user } = useAuth()
      return <button onClick={() => void completeMfa("ticket", "123456", remember)}>{user ? "in" : "go"}</button>
    }
    render(wrap(<Harness />))
    await userEvent.click(screen.getByRole("button", { name: "go" }))
    await screen.findByRole("button", { name: "in" })
    expect(calls("POST", "/api/v1/auth/trusted-devices")).toHaveLength(expected)
  })

  it("an unverified session asks for the code, with remembering off unless ticked", async () => {
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/api/v1/auth/trusted-devices" && init?.method === "GET") return json(403, { error: "mfa_required" })
      if (url === "/api/v1/auth/trusted-devices") return json(201, {})
      if (url === "/api/v1/auth/mfa/verify") return json(200, { access_token: "aal2" })
      return base(url) ?? json(404, {})
    })
    function Page() {
      return useAuth().user ? <TwoStepPage /> : null
    }
    render(wrap(<Page />))
    const box = await screen.findByRole("checkbox", { name: REMEMBER })
    expect(box).not.toBeChecked()
    await userEvent.click(box)
    await userEvent.type(screen.getByLabelText(CODE), "123456")
    await userEvent.click(screen.getByRole("button", { name: "Verify" }))
    expect(await screen.findByText("Admin workspace")).toBeInTheDocument()
    expect(calls("POST", "/api/v1/auth/trusted-devices")).toHaveLength(1)
    expect(calls("POST", "/api/v1/auth/mfa/setup")).toHaveLength(0)
  })

  it("sensitive work asks for the code, then repeats the request with the new session", async () => {
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url === "/api/v1/recipients") {
        const headers = init?.headers as Record<string, string>
        return headers.Authorization === "Bearer fresh" ? json(201, { id: 9 }) : json(403, { error: "step_up_required", detail: "Enter your authenticator code to continue" })
      }
      if (url === "/api/v1/auth/mfa/verify") return json(200, { access_token: "fresh" })
      return base(url) ?? json(404, {})
    })
    render(wrap(<StepUpDialog />))
    await waitFor(() => expect(calls("GET", "/api/v1/auth/me")).toHaveLength(1))
    const done = api.post<{ id: number }>("/recipients", { name: "Boss" })
    await userEvent.type(await screen.findByLabelText(CODE), "123456")
    await userEvent.click(screen.getByRole("button", { name: "Verify" }))
    await expect(done).resolves.toEqual({ id: 9 })
    expect(calls("POST", "/api/v1/recipients")).toHaveLength(2)
  })

  it("cancelling the code prompt leaves the action undone", async () => {
    fetchMock.mockImplementation((url: string) => {
      if (url === "/api/v1/recipients") return json(403, { error: "step_up_required", detail: "Enter your authenticator code to continue" })
      return base(url) ?? json(404, {})
    })
    render(wrap(<StepUpDialog />))
    await waitFor(() => expect(calls("GET", "/api/v1/auth/me")).toHaveLength(1))
    const done = api.post("/recipients", {}).catch((e: Error) => e.message)
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }))
    await expect(done).resolves.toContain("authenticator code")
    expect(calls("POST", "/api/v1/recipients")).toHaveLength(1)
  })

  const device = { id: 4, description: "Chrome on Windows", created_at: "2026-11-20T05:00:00Z", last_used_at: null, expires_at: "2026-11-27T05:00:00Z", current: true }

  it("lists devices and revokes one or all", async () => {
    let rows = [device, { ...device, id: 5, description: "Safari on iPhone", current: false }]
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") { rows = rows.filter((r) => r.id !== 5); return json(204, null) }
      if (url === "/api/v1/auth/trusted-devices/revoke-all") { rows = []; return json(204, null) }
      if (url === "/api/v1/auth/trusted-devices") return json(200, rows)
      return base(url) ?? json(404, {})
    })
    render(wrap(<TrustedDevicesCard />))
    expect(await screen.findByText("Chrome on Windows")).toBeInTheDocument()
    expect(screen.getByText("This device")).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Revoke Safari on iPhone" }))
    await waitFor(() => expect(screen.queryByText("Safari on iPhone")).not.toBeInTheDocument())
    await userEvent.click(screen.getByRole("button", { name: "Revoke all devices" }))
    await userEvent.click(await screen.findByRole("button", { name: "Revoke all" }))
    expect(await screen.findByText("No trusted devices")).toBeInTheDocument()
    expect(calls("POST", "/api/v1/auth/trusted-devices/revoke-all")).toHaveLength(1)
  })

  it("says so when the list cannot be loaded", async () => {
    fetchMock.mockImplementation((url: string) => base(url) ?? json(500, { detail: "Server trouble" }))
    render(wrap(<TrustedDevicesCard />))
    expect(await screen.findByText("Server trouble")).toBeInTheDocument()
    expect(screen.queryByText("No trusted devices")).not.toBeInTheDocument()
  })
})
