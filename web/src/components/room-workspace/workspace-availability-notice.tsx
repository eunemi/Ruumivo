import { Badge } from "@/components/ui";
import type { ModuleHealthState } from "@/types/room-workspace";

export interface WorkspaceAvailabilityNoticeProps {
  readonly title: string;
  readonly state: ModuleHealthState | "blocked";
  readonly message: string;
}

const STATE_META: Record<
  ModuleHealthState | "blocked",
  { readonly label: string; readonly variant: "success" | "warning" | "neutral" | "error" }
> = {
  ready: { label: "Connected", variant: "success" },
  unavailable: { label: "Unavailable", variant: "neutral" },
  disabled: { label: "Disabled", variant: "warning" },
  not_implemented: { label: "Not Implemented", variant: "neutral" },
  blocked: { label: "Blocked", variant: "warning" },
  error: { label: "Degraded", variant: "error" },
};

/**
 * Honest capability notice explaining unavailable, disabled, or unimplemented modules
 * without simulating missing functionality.
 */
export function WorkspaceAvailabilityNotice({
  title,
  state,
  message,
}: WorkspaceAvailabilityNoticeProps) {
  const meta = STATE_META[state];
  return (
    <div
      role="status"
      className="flex flex-col gap-1.5 rounded-xl border border-border bg-secondary/45 px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="space-y-0.5">
        <p className="font-medium text-foreground">{title}</p>
        <p className="text-muted-foreground">{message}</p>
      </div>
      <Badge variant={meta.variant} className="shrink-0 self-start sm:self-center">
        {meta.label}
      </Badge>
    </div>
  );
}
