"use client";

import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { LogoutButton } from "@/components/auth/logout-button";
import { ChevronDownIcon } from "@/components/dashboard/dashboard-icons";
import { UserAvatar } from "@/components/ui";
import { cn } from "@/lib/cn";

export interface AccountMenuUser {
  readonly displayName: string;
  readonly initials: string;
  readonly email: string | null;
  readonly avatarUrl?: string | null;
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
        <UserAvatar
          size="xs"
          name={user.displayName}
          initials={user.initials}
          avatarUrl={user.avatarUrl}
          decorative
        />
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
          <div className="flex items-center gap-2.5 border-b border-border px-3 py-2.5">
            <UserAvatar
              size="sm"
              name={user.displayName}
              initials={user.initials}
              avatarUrl={user.avatarUrl}
              decorative
            />
            <div className="min-w-0 flex-1">
              <p className="type-body-sm truncate font-semibold text-foreground">
                {user.displayName}
              </p>
              <p className="type-caption truncate text-muted-foreground">
                {user.email ?? "Verified Ruumivo Account"}
              </p>
            </div>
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
            <Link
              href="/settings?section=profile"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex min-h-9 items-center rounded-lg px-3 py-1.5 text-sm text-foreground transition-colors hover:bg-secondary/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              My Profile
            </Link>
            <Link
              href="/settings"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex min-h-9 items-center rounded-lg px-3 py-1.5 text-sm text-foreground transition-colors hover:bg-secondary/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Settings
            </Link>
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
