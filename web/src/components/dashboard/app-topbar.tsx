"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { RefObject } from "react";
import {
  AccountMenu,
  type AccountMenuUser,
} from "@/components/dashboard/account-menu";
import { MenuIcon } from "@/components/dashboard/dashboard-icons";

export interface AppTopbarProps {
  readonly user: AccountMenuUser;
  readonly pageTitle?: string;
  readonly isMobileNavOpen: boolean;
  readonly onOpenMobileNav: () => void;
  readonly menuTriggerRef: RefObject<HTMLButtonElement | null>;
}

function resolveTopbarMeta(pathname: string, fallbackTitle: string) {
  if (pathname.startsWith("/settings")) {
    return {
      title: "Settings",
      breadcrumb: "Settings",
      parent: null as { readonly label: string; readonly href: string } | null,
    };
  }

  if (pathname.startsWith("/projects/") && pathname.includes("/designs/")) {
    return {
      title: "Design Comparison",
      breadcrumb: "Comparison",
      parent: { label: "AI Room Designer", href: "/designer" },
    };
  }

  if (pathname.startsWith("/projects/") && pathname.endsWith("/designer")) {
    return {
      title: "AI Room Designer",
      breadcrumb: "Room Workspace",
      parent: { label: "AI Room Designer", href: "/designer" },
    };
  }

  if (pathname === "/designer" || pathname.startsWith("/designer/")) {
    return {
      title: "AI Room Designer",
      breadcrumb: "AI Room Designer",
      parent: null as { readonly label: string; readonly href: string } | null,
    };
  }

  return {
    title: fallbackTitle,
    breadcrumb: "Dashboard",
    parent: null as { readonly label: string; readonly href: string } | null,
  };
}

/**
 * Minimal sticky application header providing page context, mobile menu trigger, and account controls.
 */
export function AppTopbar({
  user,
  pageTitle = "Overview",
  isMobileNavOpen,
  onOpenMobileNav,
  menuTriggerRef,
}: AppTopbarProps) {
  const pathname = usePathname();
  const topbarMeta = resolveTopbarMeta(pathname, pageTitle);

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-background/95 backdrop-blur-sm">
      <div className="mx-auto flex min-h-16 w-full max-w-[var(--container-max)] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <button
            ref={menuTriggerRef}
            type="button"
            onClick={onOpenMobileNav}
            aria-expanded={isMobileNavOpen}
            aria-label="Open workspace navigation"
            className="inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center rounded-lg border border-border bg-surface text-foreground transition-colors hover:bg-secondary/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring lg:hidden"
          >
            <MenuIcon />
          </button>

          <div className="min-w-0">
            <nav aria-label="Breadcrumb" className="hidden sm:block">
              <ol className="flex items-center gap-1.5 font-sans text-xs text-muted-foreground">
                <li>
                  <Link
                    href="/"
                    className="rounded-sm transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    Home
                  </Link>
                </li>
                {topbarMeta.breadcrumb !== "Dashboard" ? (
                  <>
                    <li aria-hidden="true">/</li>
                    <li>
                      <Link
                        href="/dashboard"
                        className="rounded-sm transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                      >
                        Dashboard
                      </Link>
                    </li>
                  </>
                ) : null}
                {topbarMeta.parent ? (
                  <>
                    <li aria-hidden="true">/</li>
                    <li>
                      <Link
                        href={topbarMeta.parent.href}
                        className="rounded-sm transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                      >
                        {topbarMeta.parent.label}
                      </Link>
                    </li>
                  </>
                ) : null}
                <li aria-hidden="true">/</li>
                <li className="font-medium text-foreground">
                  {topbarMeta.breadcrumb}
                </li>
              </ol>
            </nav>
            <p className="font-serif text-lg font-medium leading-tight text-foreground sm:text-xl">
              {topbarMeta.title}
            </p>
          </div>
        </div>

        <AccountMenu user={user} />
      </div>
    </header>
  );
}
