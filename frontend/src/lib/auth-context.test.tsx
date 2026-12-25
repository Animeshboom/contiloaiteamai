import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { renderHook, waitFor } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import type { Role } from "./types"
import { AuthProvider, useAuth } from "./auth-context"
import { needsMfa } from "./mfa"

/** Supabase sign-in: who is asked for the authenticator code. */
const needsCode = vi.hoisted(() => vi.fn())
const signOut = vi.hoisted(() => vi.fn(() => Promise.resolve({})))
const endOthers = vi.hoisted(() => vi.fn())
vi.mock("./mfa", async (original) => ({
  ...await original<typeof import("./mfa")>(),
  supabaseNeedsCode: needsCode, endOtherSessions: endOthers, supabaseVerifyCode: () => Promise.resolve("aal2"),
}))
vi.mock("./supabase", () => ({
  usesSupabase: true,
  loginEmail: (s: string) => s,
  supabase: {
    auth: {
      signInWithPassword: () => Promise.resolve({ data: { session: { access_token: "aal1" } }, error: null }),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
      getSession: () => Promise.resolve({ data: { session: null } }),
      signOut,
    },
  },
}))

const json = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }))

async function signIn(role: Role, status: () => Promise<Response>) {
  const fetchMock = vi.fn((url: string) => {
    if (url === "/api/v1/security/two-step") return status()
    if (url === "/api/v1/auth/trusted-devices/resume") return json(200, { trusted: false })
    if (url === "/api/v1/meta/config") return json(200, { studio_timezone: "Asia/Kolkata", studio_today: "2026-12-25" })
    return json(200, { id: 1, role })
  })
  vi.stubGlobal("fetch", fetchMock)
  const { result } = renderHook(useAuth, {
    wrapper: ({ children }) => <QueryClientProvider client={new QueryClient()}><AuthProvider>{children}</AuthProvider></QueryClientProvider>,
  })
  await waitFor(() => expect(result.current.loading).toBe(false))
  return { outcome: await result.current.login("a@studio.test", "password"), fetchMock, result }
}

describe("Supabase sign-in with two-step login", () => {
  beforeEach(() => needsCode.mockResolvedValue(true))  // the account has an authenticator
  afterEach(() => vi.unstubAllGlobals())

  it.each<Role>(["admin", "team_lead", "artist"])("asks a %s who has it on", async (role) => {
    const { outcome } = await signIn(role, () => json(200, { ask_at_login: true }))
    expect(needsMfa(outcome)).toBe(true)
  })

  it.each<Role>(["admin", "team_lead", "artist"])("does not ask a %s who turned it off", async (role) => {
    const { outcome } = await signIn(role, () => json(200, { ask_at_login: false }))
    expect(needsMfa(outcome)).toBe(false)
  })

  it("asks when the setting cannot be read", async () => {
    const { outcome } = await signIn("artist", () => json(500, {}))
    expect(needsMfa(outcome)).toBe(true)
  })

  it("only tries a trusted device for admins", async () => {
    const { fetchMock } = await signIn("team_lead", () => json(200, { ask_at_login: true }))
    expect(fetchMock.mock.calls.map(([u]) => u)).not.toContain("/api/v1/auth/trusted-devices/resume")
  })
})

describe("an artist's other sessions", () => {
  afterEach(() => { vi.unstubAllGlobals(); endOthers.mockClear() })

  it("are not ended by the password, only once the code is right", async () => {
    needsCode.mockResolvedValue(true)
    const { result } = await signIn("artist", () => json(200, { ask_at_login: true }))
    expect(endOthers).not.toHaveBeenCalled()
    await result.current.completeMfa("", "123456")
    expect(endOthers).toHaveBeenCalledTimes(1)
  })

  it("are not ended while an authenticator still has to be set up", async () => {
    needsCode.mockResolvedValue(false)
    await signIn("artist", () => json(200, { ask_at_login: true }))
    expect(endOthers).not.toHaveBeenCalled()
  })

  it("are not ended when the setting cannot be read", async () => {
    needsCode.mockResolvedValue(false)
    await signIn("artist", () => json(500, {}))
    expect(endOthers).not.toHaveBeenCalled()
  })

  it("are ended at sign-in when two-step is off", async () => {
    needsCode.mockResolvedValue(false)
    await signIn("artist", () => json(200, { ask_at_login: false }))
    expect(endOthers).toHaveBeenCalledTimes(1)
  })
})
