import { Badge, Card } from "@/components/ui";
import type { UserQuotaSummaryResponse } from "@/types/ai-cost";

export interface QuotaUsageCardProps {
  readonly quota: UserQuotaSummaryResponse | null;
  readonly requestedCount?: number;
  readonly unavailableMessage?: string | null;
}

function formatUtcTimestamp(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso;
  }
  return `${new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
  }).format(parsed)} UTC`;
}

/**
 * Displays actual authorized user quota values strictly from backend APIs.
 * Never fabricates free credits, plan benefits, prices, or upgrade links.
 */
export function QuotaUsageCard({
  quota,
  requestedCount = 1,
  unavailableMessage = null,
}: QuotaUsageCardProps) {
  if (!quota) {
    return (
      <Card padding="md" elevation="none" className="space-y-2 bg-secondary/40">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="type-h4 text-foreground">AI Usage Allowance</h3>
          <Badge variant="neutral">Unavailable</Badge>
        </div>
        <p className="type-caption text-muted-foreground">
          {unavailableMessage ??
            "Live quota details are unavailable until the Ruumivo AI backend is connected."}
        </p>
      </Card>
    );
  }

  return (
    <Card padding="md" elevation="none" className="space-y-3 bg-secondary/40">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="type-h4 text-foreground">AI Usage Allowance</h3>
        <Badge variant={quota.generation_eligible ? "success" : "warning"}>
          {quota.generation_eligible ? "Eligible" : "Restricted"}
        </Badge>
      </div>

      <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
        <div>
          <dt className="text-muted-foreground">Daily Designs Remaining</dt>
          <dd className="mt-0.5 font-semibold tabular-nums text-foreground">
            {quota.daily_designs_remaining} / {quota.daily_designs_limit}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Monthly Designs Remaining</dt>
          <dd className="mt-0.5 font-semibold tabular-nums text-foreground">
            {quota.monthly_designs_remaining} / {quota.monthly_designs_limit}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Pending Requests</dt>
          <dd className="mt-0.5 font-semibold tabular-nums text-foreground">
            {quota.pending_groups} / {quota.max_pending_groups}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Requested Designs</dt>
          <dd className="mt-0.5 font-semibold tabular-nums text-foreground">
            {requestedCount}
          </dd>
        </div>
        {quota.credits_enabled ? (
          <div>
            <dt className="text-muted-foreground">Available Credits</dt>
            <dd className="mt-0.5 font-semibold tabular-nums text-foreground">
              {quota.available_credits} (reserved: {quota.reserved_credits})
            </dd>
          </div>
        ) : null}
        <div>
          <dt className="text-muted-foreground">Daily Reset</dt>
          <dd className="mt-0.5 font-medium tabular-nums text-foreground">
            {formatUtcTimestamp(quota.next_daily_reset_utc)}
          </dd>
        </div>
      </dl>

      {quota.restriction_reasons.length > 0 ? (
        <ul className="list-disc space-y-0.5 pl-4 text-xs text-warning-foreground">
          {quota.restriction_reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      ) : null}

      <p className="type-caption text-muted-foreground">
        Policy: {quota.policy_key} ({quota.policy_version}). Monthly allowance
        resets {formatUtcTimestamp(quota.next_monthly_reset_utc)}.
      </p>
    </Card>
  );
}
