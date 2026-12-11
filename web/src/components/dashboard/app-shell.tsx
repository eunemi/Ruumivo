"use client";

import { useRef, useState, type ReactNode } from "react";
import type { AccountMenuUser } from "@/components/dashboard/account-menu";
import { AppSidebar } from "@/components/dashboard/app-sidebar";
import { AppTopbar } from "@/components/dashboard/app-topbar";
import { MobileAppNavigation } from "@/components/dashboard/mobile-app-navigation";
import { Container } from "@/components/ui";

export interface AppShellProps {
  readonly user: AccountMenuUser;
  readonly pageTitle?: string;
  readonly children: ReactNode;
}

/**
 * Reusable protected workspace shell combining sidebar, sticky topbar, accessible mobile drawer, and content frame.
 */
export function AppShell({ user, pageTitle, children }: AppShellProps) {
  const [isMobileNavOpen, setIsMobileNavOpen] = useState(false);
  const menuTriggerRef = useRef<HTMLButtonElement>(null);

  return (
    <div className="min-h-dvh bg-background text-foreground">
      <a
        href="#protected-main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary-foreground"
      >
        Skip to workspace content
      </a>

      <div className="flex min-h-dvh">
        <AppSidebar />

        <div className="flex min-w-0 flex-1 flex-col">
          <AppTopbar
            user={user}
            pageTitle={pageTitle}
            isMobileNavOpen={isMobileNavOpen}
            onOpenMobileNav={() => setIsMobileNavOpen(true)}
            menuTriggerRef={menuTriggerRef}
          />

          <main
            id="protected-main"
            tabIndex={-1}
            className="flex-1 py-6 focus:outline-none sm:py-8 lg:py-10"
          >
            <Container size="default">{children}</Container>
          </main>
        </div>
      </div>

      <MobileAppNavigation
        open={isMobileNavOpen}
        onClose={() => setIsMobileNavOpen(false)}
        returnFocusRef={menuTriggerRef}
      />
    </div>
  );
}
