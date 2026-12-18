"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { LogoutButton } from "@/components/auth/logout-button";
import { DashboardIcon } from "@/components/dashboard/dashboard-icons";
import { buttonVariants } from "@/components/ui";
import {
  DASHBOARD_BOTTOM_ITEMS,
  DASHBOARD_NAV_GROUPS,
  DASHBOARD_PRIMARY_CTA,
  type DashboardNavItem,
} from "@/config/dashboard-navigation";
import { cn } from "@/lib/cn";

export interface DashboardNavListProps {
  readonly onNavigate?: () => void;
}

function DashboardNavRow({
  item,
  pathname,
  onNavigate,
}: {
  readonly item: DashboardNavItem;
  readonly pathname: string;
  readonly onNavigate?: () => void;
}) {
  if (item.status === "ready" && item.href) {
    const isActive =
      item.href === "/dashboard"
        ? pathname === "/dashboard"
        : item.href === "/designer"
          ? pathname === "/designer" ||
            (pathname.startsWith("/projects/") &&
              (pathname.endsWith("/designer") ||
                pathname.includes("/designs/")))
          : pathname === item.href;

    return (
      <Link
        href={item.href}
        onClick={onNavigate}
        aria-current={isActive ? "page" : undefined}
        className={cn(
          "group flex min-h-10 items-center justify-between gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
          isActive
            ? "border border-border bg-secondary font-medium text-foreground"
            : "border border-transparent text-muted-foreground hover:bg-secondary/65 hover:text-foreground",
        )}
      >
        <span className="flex min-w-0 items-center gap-2.5">
          <DashboardIcon
            name={item.icon}
            className={cn(
              isActive
                ? "text-primary"
                : "text-muted-foreground group-hover:text-foreground",
            )}
          />
          <span className="truncate">{item.label}</span>
        </span>
      </Link>
    );
  }

  return (
    <button
      type="button"
      aria-disabled="true"
      title={item.title ?? `${item.label} coming in an upcoming phase`}
      aria-label={`${item.label} — Coming soon`}
      className={cn(
        "flex min-h-10 w-full cursor-not-allowed items-center justify-between gap-2 rounded-lg border border-transparent px-3 py-2 text-left text-sm text-muted-foreground transition-colors",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
      )}
    >
      <span className="flex min-w-0 items-center gap-2.5">
        <DashboardIcon name={item.icon} className="text-muted-foreground" />
        <span className="truncate">{item.label}</span>
      </span>
      <span className="shrink-0 rounded-full border border-border bg-background px-2 py-0.5 font-sans text-[10px] font-medium tracking-[0.03em] text-muted-foreground">
        Soon
      </span>
    </button>
  );
}

/**
 * Shared workspace navigation tree used consistently across desktop sidebar and mobile drawer.
 */
export function DashboardNavList({ onNavigate }: DashboardNavListProps) {
  const pathname = usePathname();

  return (
    <div className="flex flex-1 flex-col justify-between gap-6">
      <div className="space-y-6">
        <div>
          <button
            type="button"
            aria-disabled="true"
            title={
              DASHBOARD_PRIMARY_CTA.title ??
              "AI Room Designer coming in an upcoming phase"
            }
            aria-label={`${DASHBOARD_PRIMARY_CTA.label} — Coming soon`}
            className={cn(
              buttonVariants({ variant: "primary", size: "md", fullWidth: true }),
              "cursor-not-allowed justify-between px-3.5 opacity-90",
            )}
          >
            <span className="flex items-center gap-2">
              <DashboardIcon name={DASHBOARD_PRIMARY_CTA.icon} />
              <span>{DASHBOARD_PRIMARY_CTA.label}</span>
            </span>
            <span className="rounded-full bg-primary-foreground/18 px-2 py-0.5 text-[10px] font-medium tracking-[0.04em] text-primary-foreground">
              Soon
            </span>
          </button>
          <p className="type-caption mt-2 px-1 text-muted-foreground">
            Room designer studio opens in a future release.
          </p>
        </div>

        <nav aria-label="Workspace navigation" className="space-y-5">
          {DASHBOARD_NAV_GROUPS.map((group) => (
            <div key={group.id} className="space-y-1.5">
              <p className="type-label px-3 text-muted-foreground">
                {group.label}
              </p>
              <ul className="space-y-1">
                {group.items.map((item) => (
                  <li key={item.id}>
                    <DashboardNavRow
                      item={item}
                      pathname={pathname}
                      onNavigate={onNavigate}
                    />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </div>

      <div className="space-y-3 border-t border-border pt-4">
        <nav aria-label="Account and support links">
          <ul className="space-y-1">
            {DASHBOARD_BOTTOM_ITEMS.map((item) => (
              <li key={item.id}>
                <DashboardNavRow
                  item={item}
                  pathname={pathname}
                  onNavigate={onNavigate}
                />
              </li>
            ))}
          </ul>
        </nav>

        <div className="pt-1">
          <LogoutButton
            variant="outline"
            size="sm"
            fullWidth
            onSubmitted={onNavigate}
          />
        </div>
      </div>
    </div>
  );
}
