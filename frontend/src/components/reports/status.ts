import type { ReportListItem } from "@/lib/types"

/** One word for where a report stands. "Ready" is approved and waiting to be sent. */
export function reportState(r: ReportListItem): "Draft" | "Ready" | "Sending" | "Sent" | "Sent to admin" | "Failed" {
  if (r.status === "sent") return "Sent"
  if (r.status === "failed") return "Failed"
  if (r.status === "approved") return r.delivery_status === "pending" ? "Sending" : "Ready"
  return r.submitted_at ? "Sent to admin" : "Draft"
}

export const STATE_TONE = { Draft: "neutral", Ready: "amber", Sending: "blue", Sent: "green", "Sent to admin": "green", Failed: "red" } as const
