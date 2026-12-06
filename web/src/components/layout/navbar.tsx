"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import { Button, Container } from "@/components/ui";
import { cn } from "@/lib/cn";

export interface NavItem {
  readonly label: string;
  readonly href?: string;
  readonly status: "ready" | "pending";
}

const NAV_ITEMS: ReadonlyArray<NavItem> = [
  { label: "Home", href: "#home", status: "ready" },
  { label: "Explore Styles", href: "#explore-styles", status: "ready" },
  { label: "How It Works", href: "#how-it-works", status: "ready" },
  { label: "Furniture", href: "#furniture", status: "ready" },
  { label: "Inspiration", href: "#transformations", status: "ready" },
];

/**
 * Sticky responsive site navigation bar for Ruumivo.
 * Unimplemented destinations remain keyboard-focusable pending controls rather than broken links.
 */
export function Navbar() {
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
            {NAV_ITEMS.map((item) =>
              item.href && item.status === "ready" ? (
                <a
                  key={item.label}
                  href={item.href}
                  className={cn(
                    "whitespace-nowrap rounded-md px-1.5 py-1 font-sans text-sm font-medium text-foreground transition-colors duration-150",
                    "hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring",
                  )}
                >
                  {item.label}
                </a>
              ) : (
                <button
                  key={item.label}
                  type="button"
                  aria-disabled="true"
                  data-nav-status="pending"
                  title="Coming soon"
                  className={cn(
                    "cursor-default whitespace-nowrap rounded-md px-1.5 py-1 font-sans text-sm font-medium text-muted-foreground transition-colors duration-150",
                    "hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring",
                  )}
                >
                  {item.label}
                </button>
              ),
            )}
          </nav>

          <div className="hidden lg:flex lg:shrink-0 lg:items-center lg:gap-3">
            <Button
              variant="ghost"
              size="sm"
              aria-disabled="true"
              data-nav-status="pending"
              title="Authentication coming in a later phase"
            >
              Log In
            </Button>
            <Button
              variant="primary"
              size="md"
              aria-disabled="true"
              data-nav-status="pending"
              title="Room design studio coming in a later phase"
            >
              Design My Room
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
              {NAV_ITEMS.map((item) =>
                item.href && item.status === "ready" ? (
                  <a
                    key={item.label}
                    href={item.href}
                    onClick={closeMobileMenu}
                    className="rounded-lg px-3 py-2.5 font-sans text-base font-medium text-foreground transition-colors duration-150 hover:bg-secondary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    {item.label}
                  </a>
                ) : (
                  <button
                    key={item.label}
                    type="button"
                    aria-disabled="true"
                    data-nav-status="pending"
                    onClick={closeMobileMenu}
                    title="Coming soon"
                    className="flex items-center justify-between rounded-lg px-3 py-2.5 text-left font-sans text-base font-medium text-muted-foreground transition-colors duration-150 hover:bg-secondary hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    <span>{item.label}</span>
                    <span className="type-caption text-muted-foreground">
                      Soon
                    </span>
                  </button>
                ),
              )}
            </nav>

            <div className="mt-4 flex flex-col gap-2.5 border-t border-border pt-4 sm:flex-row">
              <Button
                variant="outline"
                size="md"
                fullWidth
                aria-disabled="true"
                data-nav-status="pending"
                onClick={closeMobileMenu}
                title="Authentication coming in a later phase"
              >
                Log In
              </Button>
              <Button
                variant="primary"
                size="md"
                fullWidth
                aria-disabled="true"
                data-nav-status="pending"
                onClick={closeMobileMenu}
                title="Room design studio coming in a later phase"
              >
                Design My Room
              </Button>
            </div>
          </div>
        ) : null}
      </Container>
    </header>
  );
}
