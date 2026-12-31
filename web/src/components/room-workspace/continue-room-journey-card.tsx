"use client";

import Link from "next/link";
import { ArrowRightIcon } from "@/components/dashboard/dashboard-icons";
import { useRoomContext } from "@/components/room-workspace/room-context-provider";
import { Badge, Card, buttonVariants } from "@/components/ui";

/**
 * Context-aware cross-module action hub connecting AI design, customization,
 * furniture discovery, budget planning, shopping lists, and retailer comparisons.
 */
export function ContinueRoomJourneyCard() {
  const { summary } = useRoomContext();
  const actions = summary.available_actions;
  const primary = actions.find((a) => a.enabled) ?? null;

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <p className="type-label text-primary">Continue Your Journey</p>
          <h2 className="type-h3 text-foreground">Next Available Actions</h2>
          <p className="type-caption text-muted-foreground">
            Jump directly to any step without losing saved room, budget, wishlist, or shopping list records.
          </p>
        </div>
        {primary?.href ? (
          <Link
            href={primary.href}
            className={buttonVariants({ variant: "primary", size: "sm" })}
          >
            <span>{primary.label}</span>
            <ArrowRightIcon />
          </Link>
        ) : null}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {actions.map((action) => (
          <div
            key={action.id}
            className="flex flex-col justify-between gap-3 rounded-xl border border-border bg-background/60 p-3.5"
          >
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <h3 className="font-sans text-xs font-semibold text-foreground">
                  {action.label}
                </h3>
                {action.paid_ai_operation ? (
                  <Badge variant="warning">Paid AI</Badge>
                ) : null}
              </div>
              <p className="text-[11px] text-muted-foreground">
                {action.description}
              </p>
              {!action.enabled && action.reason ? (
                <p className="text-[11px] text-warning-foreground">{action.reason}</p>
              ) : null}
              {action.requires_confirmation ? (
                <p className="text-[11px] text-muted-foreground">
                  Requires explicit confirmation before execution.
                </p>
              ) : null}
            </div>

            {action.enabled && action.href ? (
              <Link
                href={action.href}
                className={buttonVariants({
                  variant: "outline",
                  size: "sm",
                  fullWidth: true,
                })}
              >
                <span>Open</span>
                <ArrowRightIcon />
              </Link>
            ) : (
              <span
                aria-disabled="true"
                className="inline-flex min-h-9 w-full items-center justify-center rounded-[4px] border border-border bg-secondary/45 px-3 text-xs font-medium text-muted-foreground"
              >
                Unavailable
              </span>
            )}
          </div>
        ))}
      </div>
    </Card>
  );
}
