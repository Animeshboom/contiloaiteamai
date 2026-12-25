import { useState, type FormEvent } from "react"
import { Link, useNavigate } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { ShieldCheck } from "lucide-react"

import { ErrorState, LoadingRows } from "@/components/common"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ConfirmDialog, Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, Input } from "@/components/ui/form-controls"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { api } from "@/lib/api"
import { twoStepPath, useAuth } from "@/lib/auth-context"
import { titleCase } from "@/lib/format"
import { useAction } from "@/lib/queries"
import type { TwoStepStatus, TwoStepUser } from "@/lib/types"
import { cn } from "@/lib/utils"

const useTwoStep = () => useQuery({ queryKey: ["two-step"], queryFn: () => api.get<TwoStepStatus>("/security/two-step") })
const CHANGED = [["two-step"], ["two-step-users"], ["trusted-devices"]]

const OnOff = ({ on }: { on: boolean }) => (on ? <Badge tone="green" dot>ON</Badge> : <Badge tone="yellow">OFF</Badge>)

function Switch({ label, on, disabled, onClick }: { label: string; on: boolean; disabled?: boolean; onClick: () => void }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={onClick}
      className={cn("relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors disabled:cursor-not-allowed disabled:opacity-60",
        on ? "border-primary bg-primary" : "border-input bg-muted")}>
      <span aria-hidden className={cn("inline-block size-4 rounded-full bg-background shadow transition-transform", on ? "translate-x-6" : "translate-x-1")} />
    </button>
  )
}

/** Your own two-step login, at the bottom of the Account card. The server decides what is allowed. */
export function TwoStepSetting() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const q = useTwoStep()
  const [confirming, setConfirming] = useState(false)
  const turnOn = useAction(() => api.put<TwoStepStatus>("/security/two-step", { enabled: true }), {
    success: "Two-step login is on", invalidate: CHANGED,
  })
  const setupPath = twoStepPath(user?.role ?? "artist")
  const s = q.data

  if (!s) return (
    <div className="border-t pt-4">{q.error ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : <LoadingRows rows={1} />}</div>
  )

  const toggle = () => {
    if (s.enabled) setConfirming(true)
    else if (s.enrolled) turnOn.mutate(undefined)
    else navigate(setupPath)
  }

  return (
    <div className="space-y-2 border-t pt-4 text-sm">
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-2 font-medium"><ShieldCheck className="size-4 text-muted-foreground" />
          Two-step login <OnOff on={s.enabled} />
        </span>
        <Switch label="Two-step login" on={s.enabled} disabled={!s.available || s.studio_required || turnOn.isPending} onClick={toggle} />
      </div>
      <p className="text-xs text-muted-foreground">
        {s.studio_required
          ? "Required by studio policy. Every account must use two-step login, so it cannot be turned off here."
          : s.enabled
            ? "Signing in needs your password and a code from your authenticator app."
            : "Signing in needs only your password."}
      </p>
      {!s.available && <p className="text-xs text-warning">{user?.role === "admin"
        ? "This setting can be changed once a pending database update has been applied."
        : "Two-step login isn't available yet: a database update is pending."}</p>}
      {!s.enrolled && (s.available ? s.enabled : user?.role === "admin") && (
        <Button asChild size="sm"><Link to={setupPath}>Set up two-step login</Link></Button>
      )}
      {s.available && s.enrolled && <BackupCodes />}
      {confirming && <TurnOffDialog onClose={() => setConfirming(false)} />}
    </div>
  )
}

/** Single-use codes for a lost phone. Shown once, when they are made. */
function BackupCodes() {
  const left = useQuery({ queryKey: ["backup-codes"], queryFn: () => api.get<{ remaining: number }>("/security/backup-codes") })
  const [confirming, setConfirming] = useState(false)
  const [codes, setCodes] = useState<string[] | null>(null)
  const make = useAction(() => api.post<{ codes: string[] }>("/security/backup-codes"), {
    invalidate: [["backup-codes"]], onSuccess: (r) => { setConfirming(false); setCodes(r.codes) },
  })
  const n = left.data?.remaining

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-3">
      <span className="text-xs text-muted-foreground">
        {n === undefined ? "Backup codes" : n ? `Backup codes: ${n} unused` : "No backup codes. Make some in case you lose your phone."}
      </span>
      <Button variant="outline" size="sm" onClick={() => setConfirming(true)}>{n ? "Replace codes" : "Make backup codes"}</Button>
      <ConfirmDialog open={confirming} onOpenChange={setConfirming} loading={make.isPending} title="Make new backup codes?"
        confirmLabel="Make codes" description="Any codes you had before stop working. The new ones are shown only once."
        onConfirm={() => make.mutate(undefined)} />
      <Dialog open={!!codes} onOpenChange={(o) => !o && setCodes(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Save your backup codes</DialogTitle>
            <DialogDescription>Keep them somewhere safe, away from your phone. Each works once, together with your password. They are not shown again.</DialogDescription>
          </DialogHeader>
          <ul aria-label="Backup codes" className="grid grid-cols-1 gap-1 rounded-md border p-3 text-center font-mono text-sm sm:grid-cols-2">
            {codes?.map((c) => <li key={c}>{c}</li>)}
          </ul>
          <DialogFooter><Button onClick={() => setCodes(null)}>I have saved them</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

function TurnOffDialog({ onClose }: { onClose: () => void }) {
  const [password, setPassword] = useState("")
  const off = useAction(() => api.put<TwoStepStatus>("/security/two-step", { enabled: false, password }), {
    success: "Two-step login is off", invalidate: CHANGED, onSuccess: onClose,
  })
  const submit = (e: FormEvent) => { e.preventDefault(); off.mutate(undefined) }
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <form className="grid gap-4" onSubmit={submit}>
          <DialogHeader>
            <DialogTitle>Turn off two-step login?</DialogTitle>
            <DialogDescription>Your password alone will then open your account, and any trusted devices are forgotten. Your authenticator app stays linked, so you can turn it back on later.</DialogDescription>
          </DialogHeader>
          <Field label="Your password" htmlFor="two-step-password">
            <Input id="two-step-password" type="password" autoComplete="current-password" required autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="destructive" loading={off.isPending} disabled={!password}>Turn off two-step login</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Admins: the studio-wide requirement, and who has two-step login on. */
export function StudioSecurityCard() {
  const mine = useTwoStep()
  const users = useQuery({ queryKey: ["two-step-users"], queryFn: () => api.get<TwoStepUser[]>("/security/users") })
  const [confirming, setConfirming] = useState(false)
  const required = Boolean(mine.data?.studio_required)
  const policy = useAction((value: boolean) => api.put<TwoStepStatus>("/security/studio-policy", { required: value }), {
    success: "Studio security policy saved", invalidate: CHANGED, onSuccess: () => setConfirming(false),
  })

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><ShieldCheck className="size-4" />Studio security</CardTitle>
        <CardDescription>Only admins see this.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-start justify-between gap-4 rounded-md border p-3">
          <div className="text-sm">
            <p className="font-medium">Require two-step login for the whole studio</p>
            <p className="text-xs text-muted-foreground">
              When on, this overrides every personal OFF setting. Anyone without an authenticator app is asked to set one up before they can continue.
            </p>
            {mine.data && !mine.data.enrolled && <p className="mt-1 text-xs text-warning">Set up two-step login for your own account first.</p>}
          </div>
          <Switch label="Require two-step login for the whole studio" on={required} disabled={!mine.data?.available || policy.isPending} onClick={() => setConfirming(true)} />
        </div>
        {users.error ? <ErrorState error={users.error} onRetry={() => void users.refetch()} />
          : !users.data ? <LoadingRows rows={3} />
          : (
            <div className="max-h-96 overflow-auto">
              <Table>
                <TableHeader><TableRow><TableHead>Name</TableHead><TableHead>Role</TableHead><TableHead>Two-step login</TableHead><TableHead>Authenticator</TableHead></TableRow></TableHeader>
                <TableBody>
                  {users.data.map((u) => (
                    <TableRow key={u.id}>
                      <TableCell><div className="font-medium">{u.full_name}</div><div className="text-xs text-muted-foreground">{u.email}</div></TableCell>
                      <TableCell className="text-xs">{titleCase(u.role)}</TableCell>
                      <TableCell><OnOff on={u.enabled} /></TableCell>
                      <TableCell className="text-xs text-muted-foreground">{u.enrolled === null ? "Held by sign-in provider" : u.enrolled ? "Set up" : "Not set up"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        <ConfirmDialog open={confirming} onOpenChange={setConfirming} loading={policy.isPending} destructive={required}
          title={required ? "Stop requiring two-step login?" : "Require two-step login for everyone?"}
          confirmLabel={required ? "Make it optional" : "Require for everyone"}
          description={required
            ? "Each person's own ON or OFF setting applies again."
            : "Everyone, including people who turned it off, must use a code from an authenticator app. Those without one must set it up before they can continue working."}
          onConfirm={() => policy.mutate(!required)} />
      </CardContent>
    </Card>
  )
}
