import { Check } from "lucide-react"

import { cn } from "@/lib/utils"

export const WORKFLOW = ["Select scope", "Review figures", "Choose template", "Generate", "Preview and edit", "Save or finalize", "Send"]

/** Where the person is between choosing a day and sending the report. */
export function WorkflowSteps({ current }: { current: number }) {
  return (
    <ol aria-label="Report steps" className="flex gap-1 overflow-x-auto pb-1 text-xs">
      {WORKFLOW.map((label, i) => (
        <li key={label} aria-current={i === current ? "step" : undefined} className="flex shrink-0 items-center gap-1.5 pr-2">
          <span className={cn("grid size-5 place-items-center rounded-full border text-[10px] font-semibold",
            i < current ? "border-success bg-success/15 text-success" : i === current ? "border-primary bg-primary text-primary-foreground" : "text-muted-foreground")}>
            {i < current ? <Check className="size-3" /> : i + 1}
          </span>
          <span className={i <= current ? "font-medium" : "text-muted-foreground"}>{label}</span>
        </li>
      ))}
    </ol>
  )
}
