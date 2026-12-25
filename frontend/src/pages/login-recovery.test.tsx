import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"

import LoginPage from "./login"

const auth = vi.hoisted(() => ({
  login: vi.fn(() => Promise.resolve({ mfaRequired: true, mfaToken: "ticket", user: { role: "artist" } })),
  completeMfa: vi.fn(), logout: vi.fn(),
}))
vi.mock("@/lib/auth-context", async (original) => ({
  ...await original<typeof import("@/lib/auth-context")>(), useAuth: () => ({ user: null, ...auth }),
}))
vi.mock("@/components/theme-toggle", () => ({ ThemeToggle: () => null }))

const json = (status: number, body: unknown) =>
  Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }))

describe("lost phone at sign-in", () => {
  afterEach(() => { vi.unstubAllGlobals(); vi.clearAllMocks() })

  it("uses a backup code with the password, then asks to sign in again", async () => {
    let attempt = 0
    const fetchMock = vi.fn(() => (++attempt === 1 ? json(422, { detail: "That backup code is not valid or has already been used" }) : json(204, null)))
    vi.stubGlobal("fetch", fetchMock)
    render(<MemoryRouter><LoginPage /></MemoryRouter>)
    await userEvent.type(screen.getByLabelText("Email or Employee ID"), "EMP001")
    await userEvent.type(screen.getByLabelText("Password"), "secret-password")
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }))
    await userEvent.click(await screen.findByRole("button", { name: "Lost your phone? Use a backup code" }))
    await userEvent.type(screen.getByLabelText("Backup code"), "abcd-efgh-jkmn-pqrs")
    await userEvent.type(screen.getByLabelText("Your password again"), "secret-password")
    await userEvent.click(screen.getByRole("button", { name: "Remove old authenticator" }))
    expect(await screen.findByRole("alert")).toHaveTextContent("not valid")
    await userEvent.click(screen.getByRole("button", { name: "Remove old authenticator" }))
    expect(await screen.findByRole("status")).toHaveTextContent("Sign in again")
    expect(auth.logout).toHaveBeenCalled()
    const [url, init] = fetchMock.mock.calls[1] as unknown as [string, RequestInit]
    expect(url).toBe("/api/v1/security/recover")
    expect(JSON.parse(String(init.body))).toEqual({ code: "abcd-efgh-jkmn-pqrs", password: "secret-password", mfa_token: "ticket" })
  })
})
