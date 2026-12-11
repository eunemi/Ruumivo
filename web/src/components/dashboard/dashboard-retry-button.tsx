"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";
import { RefreshIcon } from "@/components/dashboard/dashboard-icons";
import { Button } from "@/components/ui";

/**
 * Triggers a clean Next.js server re-fetch when transient database errors occur on the dashboard.
 */
export function DashboardRetryButton() {
  const router = useRouter();
  const [isPending, startTransition] = useTransition();

  return (
    <Button
      variant="outline"
      size="sm"
      disabled={isPending}
      onClick={() => {
        startTransition(() => {
          router.refresh();
        });
      }}
    >
      <RefreshIcon />
      <span>{isPending ? "Refreshing..." : "Try Again"}</span>
    </Button>
  );
}
