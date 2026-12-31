"use client";

import Link from "next/link";
import { useRoomContext } from "@/components/room-workspace/room-context-provider";
import { Badge, Card } from "@/components/ui";
import type { JourneyStepStatus } from "@/types/room-workspace";

const STEP_STATUS_META: Record<
  JourneyStepStatus,
  { readonly label: string; readonly variant: "success" | "warning" | "neutral" }
> = {
  completed: { label: "Done", variant: "success" },
  in_progress: { label: "Active", variant: "warning" },
  available: { label: "Ready", variant: "neutral" },
  unavailable: { label: "Pending", variant: "neutral" },
  not_implemented: { label: "Not Built", variant: "neutral" },
  blocked: { label: "Disabled", variant: "warning" },
};

/**
 * Displays actual persisted completion across the 18-step Design-to-Shop journey.
 * Never fabricates percentages or counts unverified/visited steps as completed.
 */
export function RoomProgressSummary() {
  const { summary } = useRoomContext();
  const steps = summary.journey_steps;
  const completedCount = steps.filter((s) => s.status === "completed").length;
  const verifiableSteps = steps.filter(
    (s) => s.status !== "unavailable" && s.status !== "not_implemented",
  ).length;
  const unavailableCount = steps.filter(
    (s) => s.status === "unavailable" || s.status === "not_implemented",
  ).length;

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <p className="type-label text-primary">Journey Progress</p>
          <h2 className="type-h3 text-foreground">Persisted Design-to-Shop Steps</h2>
          <p className="type-caption text-muted-foreground">
            Derived strictly from saved database records — visiting a tab never marks a step complete. Optional steps may be skipped freely.
          </p>
        </div>
        <div className="text-left sm:text-right">
          <p className="font-sans text-2xl font-semibold text-foreground tabular-nums">
            {completedCount} / {steps.length}
          </p>
          <p className="type-caption text-muted-foreground tabular-nums">
            {verifiableSteps} verifiable · {unavailableCount} unavailable/unbuilt
          </p>
        </div>
      </div>

      <ol className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {steps.map((step) => {
          const meta = STEP_STATUS_META[step.status];
          const content = (
            <div className="flex h-full flex-col justify-between gap-2 rounded-lg border border-border bg-background/60 p-3">
              <div className="flex items-start justify-between gap-2">
                <span className="font-sans text-xs font-medium text-foreground tabular-nums">
                  {step.step_number}. {step.label}
                </span>
                <Badge variant={meta.variant} className="shrink-0">
                  {meta.label}
                </Badge>
              </div>
              {step.reason ? (
                <p className="text-[11px] text-muted-foreground">{step.reason}</p>
              ) : step.optional ? (
                <p className="text-[11px] text-muted-foreground">Optional step</p>
              ) : null}
            </div>
          );

          return (
            <li key={step.id}>
              {step.href &&
              step.status !== "not_implemented" &&
              step.status !== "unavailable" ? (
                <Link
                  href={step.href}
                  className="block h-full rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                >
                  {content}
                </Link>
              ) : (
                content
              )}
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
