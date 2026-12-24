import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { MonitorSmartphone } from "lucide-react"

import { EmptyState, ErrorState, LoadingRows } from "@/components/common"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ConfirmDialog } from "@/components/ui/dialog"
import { api } from "@/lib/api"
import { formatDateTime } from "@/lib/format"
import { useAction } from "@/lib/queries"
import type { TrustedDevice } from "@/lib/types"

export function TrustedDevicesCard() {
  const devices = useQuery({ queryKey: ["trusted-devices"], queryFn: () => api.get<TrustedDevice[]>("/auth/trusted-devices") })
  const [confirmAll, setConfirmAll] = useState(false)
  const revoke = useAction((d: TrustedDevice) => api.del(`/auth/trusted-devices/${d.id}`), {
    success: "Device removed", invalidate: [["trusted-devices"]],
  })
  const revokeAll = useAction(() => api.post("/auth/trusted-devices/revoke-all"), {
    success: "All trusted devices removed", invalidate: [["trusted-devices"]], onSuccess: () => setConfirmAll(false),
  })

  return (
    <Card>
      <CardHeader>
        <CardTitle>Trusted devices</CardTitle>
        <CardDescription>These can sign in with your password alone for 7 days. Sensitive changes still need your code.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {devices.error && !devices.data ? <ErrorState error={devices.error} onRetry={() => void devices.refetch()} />
          : !devices.data ? <LoadingRows rows={2} />
          : devices.data.length === 0 ? <EmptyState icon={<MonitorSmartphone />} title="No trusted devices" description="Tick “Remember this device” when you enter your code." />
          : (
            <>
              <ul className="divide-y rounded-md border">
                {devices.data.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 text-sm">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 font-medium">{d.description}{d.current && <Badge tone="green">This device</Badge>}</div>
                      <div className="text-xs text-muted-foreground">
                        Trusted {formatDateTime(d.created_at)} · Last used {d.last_used_at ? formatDateTime(d.last_used_at) : "not yet"} · Expires {formatDateTime(d.expires_at)}
                      </div>
                    </div>
                    <Button variant="outline" size="sm" aria-label={`Revoke ${d.description}`} disabled={revoke.isPending} onClick={() => revoke.mutate(d)}>Revoke</Button>
                  </li>
                ))}
              </ul>
              <Button variant="outline" size="sm" onClick={() => setConfirmAll(true)}>Revoke all devices</Button>
            </>
          )}
        <ConfirmDialog open={confirmAll} onOpenChange={setConfirmAll} title="Revoke all trusted devices?" confirmLabel="Revoke all" destructive
          description="Every device will need your authenticator code at its next sign-in." loading={revokeAll.isPending}
          onConfirm={() => revokeAll.mutate(undefined)} />
      </CardContent>
    </Card>
  )
}
