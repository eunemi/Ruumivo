"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { LogoutButton } from "@/components/auth/logout-button";
import { ChevronDownIcon } from "@/components/dashboard/dashboard-icons";
import { cn } from "@/lib/cn";

export interface AccountMenuUser {
  readonly displayName: string;
  readonly initials: string;
  readonly email: string | null;
}

export interface AccountMenuProps {
  readonly user: AccountMenuUser;
}

/**
 * Authenticated account dropdown displaying verified user identity and functional Sign Out.
 * Unimplemented destinations remain clearly identified without broken navigation.
 */
export function AccountMenu({ user }: AccountMenuProps) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) {
      return;
    }

    const handlePointerDown = (event: PointerEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };

    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        aria-expanded={open}
        aria-haspopup="menu"
        aria-controls={open ? menuId : undefined}
        aria-label={`Account menu for ${user.displayName}`}
        onClick={() => setOpen((current) => !current)}
        className={cn(
          "flex min-h-10 items-center gap-2.5 rounded-full border border-border bg-surface py-1 pl-1.5 pr-3 text-sm text-foreground transition-colors",
          "hover:bg-secondary/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        )}
      >
        <span
          aria-hidden="true"
          className="inline-flex size-7 shrink-0 items-center justify-center rounded-full bg-primary font-sans text-xs font-semibold text-primary-foreground"
        >
          {user.initials}
        </span>
        <span className="hidden max-w-[160px] truncate font-medium sm:inline">
          {user.displayName}
        </span>
        <ChevronDownIcon
          className={cn(
            "text-muted-foreground transition-transform duration-150",
            open && "rotate-180",
          )}
        />
      </button>

      {open ? (
        <div
          id={menuId}
          role="menu"
          aria-label="Account options"
          className="absolute right-0 top-[calc(100%+0.5rem)] z-40 w-64 rounded-xl border border-border bg-surface p-2 shadow-[var(--shadow-elevated)]"
        >
          <div className="border-b border-border px-3 py-2.5">
            <p className="type-body-sm truncate font-semibold text-foreground">
              {user.displayName}
            </p>
            <p className="type-caption truncate text-muted-foreground">
              {user.email ?? "Verified Ruumivo Account"}
            </p>
          </div>

          <div className="py-1.5" role="none">
            <Link
              href="/dashboard"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex min-h-9 items-center rounded-lg px-3 py-1.5 text-sm text-foreground transition-colors hover:bg-secondary/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Dashboard Overview
            </Link>
            <Link
              href="/"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex min-h-9 items-center rounded-lg px-3 py-1.5 text-sm text-foreground transition-colors hover:bg-secondary/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Public Home
            </Link>
          </div>

          <div
            className="space-y-0.5 border-t border-border py-1.5"
            role="none"
          >
            <button
              type="button"
              role="menuitem"
              aria-disabled="true"
              title="Profile management (/settings) coming in an upcoming phase"
              aria-label="My Profile — Coming soon"
              className="flex min-h-9 w-full cursor-not-allowed items-center justify-between rounded-lg px-3 py-1.5 text-left text-sm text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <span>My Profile</span>
              <span className="rounded-full border border-border bg-background px-2 py-0.5 text-[10px] font-medium">
                Soon
              </span>
            </button>
            <button
              type="button"
              role="menuitem"
              aria-disabled="true"
              title="Account settings (/settings) coming in an upcoming phase"
              aria-label="Settings — Coming soon"
              className="flex min-h-9 w-full cursor-not-allowed items-center justify-between rounded-lg px-3 py-1.5 text-left text-sm text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <span>Settings</span>
              <span className="rounded-full border border-border bg-background px-2 py-0.5 text-[10px] font-medium">
                Soon
              </span>
            </button>
          </div>

          <div className="border-t border-border pt-2">
            <LogoutButton
              variant="ghost"
              size="sm"
              fullWidth
              className="justify-start px-3"
              onSubmitted={() => setOpen(false)}
            />
          </div>
        </div>
      ) : null}
    </div>
  );
}
