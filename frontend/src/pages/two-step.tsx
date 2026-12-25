import { useEffect, useState, type FormEvent } from "react"
import { Link, useNavigate } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { LogOut, ShieldCheck } from "lucide-react"
import QRCode from "qrcode"

import { ErrorState, LoadingRows } from "@/components/common"
import { RememberDeviceCheckbox } from "@/components/remember-device"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Field, Input } from "@/components/ui/form-controls"
import { api, ApiError, errorMessage } from "@/lib/api"
import { homeFor, useAuth } from "@/lib/auth-context"
import { rememberThisDevice } from "@/lib/remember-device"
import { endOtherSessions, supabaseConfirmEnroll, supabaseEnroll, supabaseHasAal2, supabaseHasFactor, supabaseVerifyCode } from "@/lib/mfa"
import { usesSupabase } from "@/lib/supabase"
import type { TwoStepStatus, TokenResponse } from "@/lib/types"

/** "JBSWY3DPEHPK3PXP" -> "JBSW Y3DP EHPK 3PXP" for typing into an app by hand. */
const groupSecret = (s: string) => s.replace(/\s+/g, "").match(/.{1,4}/g)?.join(" ") ?? s

type Setup =
  | { kind: "done" }
  | { kind: "verify" }  // two-step is set up; this session just needs the code
  | { kind: "enroll"; qr: string; secret: string; factorId?: string }
  | { kind: "unavailable" }  // the database update is pending: nothing could be saved, so nothing is offered
  | { kind: "unsaved" }  // the authenticator is set up, but the On setting is not saved yet

/** May this session use the workspace already (code entered, or an admin's trusted device)? */
async function sessionPasses(isAdmin: boolean): Promise<boolean> {
  try {
    await api.get(isAdmin ? "/auth/trusted-devices" : "/me/announcements")
    return true
  } catch (e) {
    if (e instanceof ApiError && e.code === "mfa_required") return false
    throw e
  }
}

/** Start (or continue) two-step setup. POSTs to the API in local mode, so it must not refetch on its own:
 * every /auth/mfa/setup call makes a new secret and the QR code already scanned would stop matching. */
async function loadSetup(mfaEnabled: boolean, isAdmin: boolean): Promise<Setup> {
  // Admins have used two-step login since before the database update, so theirs does not wait for it.
  const status = await api.get<TwoStepStatus>("/security/two-step")
  if (!status.available && !isAdmin) return { kind: "unavailable" }
  const done: Setup = !status.available || status.enabled ? { kind: "done" } : { kind: "unsaved" }
  if (usesSupabase) {
    if (await supabaseHasAal2()) return done
    if (await supabaseHasFactor()) return (await sessionPasses(isAdmin)) ? done : { kind: "verify" }
    const e = await supabaseEnroll()
    return { kind: "enroll", qr: e.qrCode, secret: e.secret, factorId: e.factorId }
  }
  if (mfaEnabled) return (await sessionPasses(isAdmin)) ? done : { kind: "verify" }
  const res = await api.post<{ secret: string; otpauth_uri: string }>("/auth/mfa/setup")
  const svg = await QRCode.toString(res.otpauth_uri, { type: "svg", margin: 1, width: 200 })
  return { kind: "enroll", qr: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`, secret: res.secret }
}

export default function TwoStepPage() {
  const { user, logout, setToken, refreshUser, mfaSetupRequired } = useAuth()
  const navigate = useNavigate()
  const isAdmin = user?.role === "admin"
  const home = homeFor(user?.role ?? "admin")
  const [code, setCode] = useState("")
  const [remember, setRemember] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const setup = useQuery({
    queryKey: ["mfa-setup"],
    queryFn: () => loadSetup(Boolean(user?.mfa_enabled), isAdmin),
    staleTime: Infinity, gcTime: 0, retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false,
  })
  const [unsaved, setUnsaved] = useState(false)
  const state: Setup | undefined = unsaved ? { kind: "unsaved" } : setup.data

  useEffect(() => {
    if (state?.kind === "done") void refreshUser()
  }, [state?.kind, refreshUser])

  async function finish() {
    if (isAdmin && remember) await rememberThisDevice()
    await refreshUser()
    if (usesSupabase && user?.role === "artist") endOtherSessions()
    navigate(home, { replace: true })
  }

  /** With Supabase the authenticator lives there, so the API has to be told to turn the setting on. Until it
   * says it saved it, this is not reported as done. */
  async function saveSetting() {
    try {
      await api.put("/security/two-step", { enabled: true })
      return true
    } catch (e) {
      setUnsaved(true)
      setError(`Two-step login is not on yet: the setting could not be saved. ${errorMessage(e)}`)
      return false
    }
  }

  async function retry() {
    setBusy(true)
    setError(null)
    try {
      if (await saveSetting()) await finish()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!state || (state.kind !== "enroll" && state.kind !== "verify")) return
    setBusy(true)
    setError(null)
    try {
      let token: string
      if (!usesSupabase) {
        const res = await api.post<TokenResponse>(state.kind === "verify" ? "/auth/mfa/verify" : "/auth/mfa/enable", { code: code.trim() })
        if (!res.access_token) throw new Error("Setup failed. Try again.")
        token = res.access_token
      } else if (state.kind === "enroll" && state.factorId) {
        token = await supabaseConfirmEnroll(state.factorId, code.trim())
      } else {
        token = await supabaseVerifyCode(code.trim())
      }
      setToken(token)  // the new token counts as two-step; older password-only sessions end
      // The API saves the setting itself in local mode. Before the database update an admin has nothing to save.
      if (usesSupabase && state.kind === "enroll" && (await api.get<TwoStepStatus>("/security/two-step")).available
        && !(await saveSetting())) return
      await finish()
    } catch (err) {
      setCode("")
      setError(errorMessage(err))  // 422 = the code didn't match
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="grid min-h-screen place-items-center p-4">
      <Card className="w-full max-w-lg">
        <CardHeader>
          <CardTitle className="flex items-center gap-2"><ShieldCheck className="size-5 text-primary" />
            {state?.kind === "verify" ? "Enter your two-step code" : "Set up two-step login"}
          </CardTitle>
          <CardDescription>
            Signing in then needs a code from an authenticator app on your phone as well as your password.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          {setup.error ? <ErrorState error={setup.error} onRetry={() => void setup.refetch()} /> : !state ? <LoadingRows rows={3} /> : state.kind === "unavailable" ? (
            <p className="text-sm">Two-step login isn't available yet: a database update is pending. Your sign-in works as before.</p>
          ) : state.kind === "unsaved" ? (
            <div className="space-y-3 text-sm">
              <p>Your authenticator app is set up, but two-step login is <strong>not turned on yet</strong>.</p>
              {error && <p role="alert" className="text-destructive">{error}</p>}
              <Button onClick={() => void retry()} loading={busy}>Turn it on</Button>
            </div>
          ) : state.kind === "done" ? (
            <div className="space-y-3 text-sm">
              <p>Two-step login is on for this account.</p>
              <Button asChild><Link to={home}>{isAdmin ? "Go to the admin workspace" : "Go to my workspace"}</Link></Button>
            </div>
          ) : (
            <form onSubmit={submit} className="space-y-5">
              {state.kind === "enroll" && (
                <ol className="list-decimal space-y-4 pl-5 text-sm">
                  <li>
                    Install <strong>Google Authenticator</strong>, <strong>Microsoft Authenticator</strong> or <strong>Authy</strong> on your phone.
                  </li>
                  <li>
                    In the app, add an account and scan this QR code:
                    <img src={state.qr} alt="QR code for your authenticator app" className="mt-3 size-48 rounded-md border bg-white p-2" />
                    <div className="mt-3 text-xs text-muted-foreground">Can't scan it? Choose "enter a setup key" and type:</div>
                    <div className="mt-1 select-all rounded-md border bg-muted/50 px-3 py-2 font-mono text-sm tracking-wider" data-testid="mfa-secret">
                      {groupSecret(state.secret)}
                    </div>
                  </li>
                  <li>Type the 6-digit code the app shows to finish.</li>
                </ol>
              )}
              <Field label="Enter the 6-digit code from your authenticator app" htmlFor="setup-code">
                <Input id="setup-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required
                  className="font-mono text-lg tracking-[0.4em]" placeholder="123456" value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} />
              </Field>
              {isAdmin && <RememberDeviceCheckbox checked={remember} onChange={setRemember} />}
              {error && <p role="alert" className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">{error}</p>}
              <Button type="submit" className="w-full" loading={busy} disabled={code.length !== 6}>
                {state.kind === "verify" ? "Verify" : "Turn on two-step login"}
              </Button>
              {state.kind === "verify" && <p className="text-center text-xs text-muted-foreground">Lost your phone? Sign out, sign in again and choose “Use a backup code”.</p>}
            </form>
          )}
          <div className="flex justify-between gap-2 border-t pt-4">
            {/* Setting it up by choice: there is a way back. When it is required, there isn't. */}
            {mfaSetupRequired ? <span /> : <Button variant="ghost" size="sm" asChild><Link to={`${home}/settings`}>Back to Settings</Link></Button>}
            <Button variant="ghost" size="sm" onClick={() => { logout(); navigate("/login") }}><LogOut />Sign out</Button>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
