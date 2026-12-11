"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { LogoutButton } from "@/components/auth/logout-button";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import { Button, buttonVariants, Container, UserAvatar } from "@/components/ui";
import {
  DASHBOARD_ACTION,
  DESIGN_MY_ROOM_CTA,
  LOGIN_ACTION,
  PRIMARY_NAV_ITEMS,
  type NavigationItem,
} from "@/config/navigation";
import { cn } from "@/lib/cn";

export interface NavbarUserSummary {
  readonly displayName: string;
  readonly initials?: string;
  readonly avatarUrl?: string | null;
}

export interface NavbarProps {
  readonly user?: NavbarUserSummary | null;
}

/**
 * Sticky responsive site navigation bar for Ruumivo.
 * Unimplemented destinations remain keyboard-focusable pending controls rather than broken links.
 */
export function Navbar({ user = null }: NavbarProps) {
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!isMobileMenuOpen) {
      return;
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsMobileMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isMobileMenuOpen]);

  const closeMobileMenu = () => setIsMobileMenuOpen(false);

  const renderNavItem = (item: NavigationItem, variant: "desktop" | "mobile") => {
    const isDesktop = variant === "desktop";

    if (item.href && item.status === "ready") {
      return (
        <a
          key={item.label}
          href={item.href}
          onClick={isDesktop ? undefined : closeMobileMenu}
          className={cn(
            "font-sans font-medium text-foreground transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-ring",
            isDesktop
              ? "whitespace-nowrap rounded-md px-1.5 py-1 text-sm hover:text-primary focus-visible:outline-offset-4"
              : "rounded-lg px-3 py-2.5 text-base hover:bg-secondary focus-visible:outline-offset-2",
          )}
        >
          {item.label}
        </a>
      );
    }

    return (
      <button
        key={item.label}
        type="button"
        aria-disabled="true"
        data-nav-status="pending"
        onClick={isDesktop ? undefined : closeMobileMenu}
        title={item.title ?? "Coming soon"}
        className={cn(
          "cursor-default font-sans font-medium text-muted-foreground transition-colors duration-150 hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring",
          isDesktop
            ? "whitespace-nowrap rounded-md px-1.5 py-1 text-sm focus-visible:outline-offset-4"
            : "flex items-center justify-between rounded-lg px-3 py-2.5 text-left text-base hover:bg-secondary focus-visible:outline-offset-2",
        )}
      >
        <span>{item.label}</span>
        {isDesktop ? null : (
          <span className="type-caption text-muted-foreground">Soon</span>
        )}
      </button>
    );
  };

  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background text-foreground">
      <Container>
        <div className="flex h-16 items-center justify-between gap-4 lg:h-20">
          <Link
            href="/"
            aria-label="Ruumivo home"
            className="inline-flex shrink-0 items-center rounded-md py-1 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
          >
            <RuumivoWordmark size="md" />
          </Link>

          <nav
            aria-label="Primary navigation"
            className="hidden lg:flex lg:items-center lg:gap-6 xl:gap-8"
          >
            {PRIMARY_NAV_ITEMS.map((item) => renderNavItem(item, "desktop"))}
          </nav>

          <div className="hidden lg:flex lg:shrink-0 lg:items-center lg:gap-3">
            {user ? (
              <>
                <Link
                  href="/settings?section=profile"
                  aria-label={`Manage profile for ${user.displayName}`}
                  className="inline-flex items-center gap-2 rounded-full border border-border bg-secondary py-1 pr-3 pl-1 font-sans text-xs font-medium text-foreground transition-colors hover:bg-secondary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  title={`${user.displayName} — Account settings`}
                >
                  <UserAvatar
                    size="xs"
                    name={user.displayName}
                    initials={
                      user.initials ??
                      (user.displayName.trim()[0]?.toUpperCase() || "R")
                    }
                    avatarUrl={user.avatarUrl}
                    decorative
                    className="size-6 text-[11px]"
                  />
                  <span className="max-w-[130px] truncate">
                    {user.displayName}
                  </span>
                </Link>
                {DASHBOARD_ACTION.href && DASHBOARD_ACTION.status === "ready" ? (
                  <Link
                    href={DASHBOARD_ACTION.href}
                    className={buttonVariants({ variant: "secondary", size: "sm" })}
                  >
                    {DASHBOARD_ACTION.label}
                  </Link>
                ) : null}
                <LogoutButton variant="ghost" size="sm" />
              </>
            ) : LOGIN_ACTION.href && LOGIN_ACTION.status === "ready" ? (
              <Link
                href={LOGIN_ACTION.href}
                className={buttonVariants({ variant: "ghost", size: "sm" })}
              >
                {LOGIN_ACTION.label}
              </Link>
            ) : (
              <Button
                variant="ghost"
                size="sm"
                aria-disabled="true"
                data-nav-status={LOGIN_ACTION.status}
                data-planned-route={LOGIN_ACTION.plannedRoute}
                title={LOGIN_ACTION.title}
              >
                {LOGIN_ACTION.label}
              </Button>
            )}
            <Button
              variant="primary"
              size="md"
              aria-disabled="true"
              data-cta-status={DESIGN_MY_ROOM_CTA.status}
              data-planned-route={DESIGN_MY_ROOM_CTA.plannedRoute}
              title={DESIGN_MY_ROOM_CTA.title}
            >
              {DESIGN_MY_ROOM_CTA.label}
            </Button>
          </div>

          <button
            ref={menuButtonRef}
            type="button"
            aria-expanded={isMobileMenuOpen}
            aria-controls="mobile-navigation-panel"
            aria-label={
              isMobileMenuOpen ? "Close navigation menu" : "Open navigation menu"
            }
            onClick={() => setIsMobileMenuOpen((prev) => !prev)}
            className={cn(
              "inline-flex h-11 w-11 items-center justify-center rounded-lg border border-border-strong bg-surface text-foreground transition-colors duration-150 lg:hidden",
              "hover:bg-secondary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            )}
          >
            {isMobileMenuOpen ? (
              <svg
                width="20"
                height="20"
                viewBox="0 0 20 20"
                fill="none"
                aria-hidden="true"
              >
                <path
                  d="M5 5L15 15M15 5L5 15"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                />
              </svg>
            ) : (
              <svg
                width="20"
                height="20"
                viewBox="0 0 20 20"
                fill="none"
                aria-hidden="true"
              >
                <path
                  d="M3 5.5H17M3 10H17M3 14.5H17"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                />
              </svg>
            )}
          </button>
        </div>

        {isMobileMenuOpen ? (
          <div
            id="mobile-navigation-panel"
            className="border-t border-border py-4 lg:hidden"
          >
            <nav
              aria-label="Mobile navigation"
              className="flex flex-col gap-1"
            >
              {PRIMARY_NAV_ITEMS.map((item) => renderNavItem(item, "mobile"))}
            </nav>

            <div
              className={cn(
                "mt-4 flex flex-col gap-2.5 border-t border-border pt-4",
                !user && "sm:flex-row sm:items-center",
              )}
            >
              {user ? (
                <div className="flex w-full flex-col gap-2">
                  <div className="flex items-center justify-between gap-2">
                    <Link
                      href="/settings?section=profile"
                      onClick={closeMobileMenu}
                      className="inline-flex min-w-0 items-center gap-2 rounded-lg py-1 font-sans text-sm font-medium text-foreground hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      <UserAvatar
                        size="xs"
                        name={user.displayName}
                        initials={
                          user.initials ??
                          (user.displayName.trim()[0]?.toUpperCase() || "R")
                        }
                        avatarUrl={user.avatarUrl}
                        decorative
                      />
                      <span className="truncate font-semibold">
                        {user.displayName}
                      </span>
                    </Link>
                    <Link
                      href="/settings"
                      onClick={closeMobileMenu}
                      className="type-caption shrink-0 font-medium text-primary underline decoration-border-strong underline-offset-4"
                    >
                      Settings
                    </Link>
                  </div>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    {DASHBOARD_ACTION.href && DASHBOARD_ACTION.status === "ready" ? (
                      <Link
                        href={DASHBOARD_ACTION.href}
                        onClick={closeMobileMenu}
                        className={buttonVariants({
                          variant: "secondary",
                          size: "md",
                          fullWidth: true,
                        })}
                      >
                        {DASHBOARD_ACTION.label}
                      </Link>
                    ) : null}
                    <LogoutButton
                      variant="outline"
                      size="md"
                      fullWidth
                      onSubmitted={closeMobileMenu}
                    />
                  </div>
                </div>
              ) : LOGIN_ACTION.href && LOGIN_ACTION.status === "ready" ? (
                <Link
                  href={LOGIN_ACTION.href}
                  onClick={closeMobileMenu}
                  className={buttonVariants({
                    variant: "outline",
                    size: "md",
                    fullWidth: true,
                  })}
                >
                  {LOGIN_ACTION.label}
                </Link>
              ) : (
                <Button
                  variant="outline"
                  size="md"
                  fullWidth
                  aria-disabled="true"
                  data-nav-status={LOGIN_ACTION.status}
                  data-planned-route={LOGIN_ACTION.plannedRoute}
                  onClick={closeMobileMenu}
                  title={LOGIN_ACTION.title}
                >
                  {LOGIN_ACTION.label}
                </Button>
              )}
              <Button
                variant="primary"
                size="md"
                fullWidth
                aria-disabled="true"
                data-cta-status={DESIGN_MY_ROOM_CTA.status}
                data-planned-route={DESIGN_MY_ROOM_CTA.plannedRoute}
                onClick={closeMobileMenu}
                title={DESIGN_MY_ROOM_CTA.title}
              >
                {DESIGN_MY_ROOM_CTA.label}
              </Button>
            </div>
          </div>
        ) : null}
      </Container>
    </header>
  );
}
