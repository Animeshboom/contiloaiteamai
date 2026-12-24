import { useEffect, useRef, useState, type FormEvent } from "react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, Input } from "@/components/ui/form-controls"
import { api, auth, errorMessage } from "@/lib/api"
import { useAuth } from "@/lib/auth-context"
import { supabaseVerifyCode } from "@/lib/mfa"
import { usesSupabase } from "@/lib/supabase"
import type { TokenResponse } from "@/lib/types"

/** Asks for the authenticator code when the server wants a fresh one for sensitive work (a trusted device or an
 * older code is not enough), then lets the waiting request run again. */
export function StepUpDialog() {
  const { setToken } = useAuth()
  const [open, setOpen] = useState(false)
  const [code, setCode] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const waiting = useRef<((verified: boolean) => void)[]>([])

  useEffect(() => {
    auth.onStepUp(() => new Promise<boolean>((resolve) => {
      waiting.current.push(resolve)
      setOpen(true)
    }))
    return () => auth.onStepUp(null)
  }, [])

  function finish(verified: boolean) {
    setOpen(false)
    setCode("")
    setError(null)
    waiting.current.splice(0).forEach((resolve) => resolve(verified))
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      if (usesSupabase) setToken(await supabaseVerifyCode(code))
      else {
        const res = await api.post<TokenResponse>("/auth/mfa/verify", { code })
        if (!res.access_token) throw new Error("Verification failed. Try again.")
        setToken(res.access_token)
      }
      finish(true)
    } catch (err) {
      setCode("")
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !o && finish(false)}>
      <DialogContent>
        <form onSubmit={submit} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Confirm it's you</DialogTitle>
            <DialogDescription>This change needs a current code from your authenticator app, even on a trusted device.</DialogDescription>
          </DialogHeader>
          <Field label="Enter the 6-digit code from your authenticator app" htmlFor="step-up-code">
            <Input id="step-up-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required autoFocus
              className="font-mono text-lg tracking-[0.4em]" placeholder="123456" value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} />
          </Field>
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => finish(false)}>Cancel</Button>
            <Button type="submit" loading={busy} disabled={code.length !== 6}>Verify</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
