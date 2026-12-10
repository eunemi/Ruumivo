import Image from "next/image";
import type { ReactNode } from "react";
import { AuthHeader } from "@/components/auth/auth-header";

export interface AuthLayoutProps {
  readonly children: ReactNode;
}

/**
 * Shared split-screen authentication shell (~48% form area, ~52% interior photography on desktop).
 * Mobile prioritizes the form directly without a full-height decorative photo.
 */
export function AuthLayout({ children }: AuthLayoutProps) {
  return (
    <div className="min-h-screen bg-background text-foreground lg:grid lg:grid-cols-[48fr_52fr]">
      <a
        href="#auth-main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-lg focus:border focus:border-primary focus:bg-surface focus:px-4 focus:py-2.5 focus:font-sans focus:text-sm focus:font-medium focus:text-foreground focus:shadow-[var(--shadow-elevated)]"
      >
        Skip to authentication form
      </a>

      <div className="flex min-h-screen flex-col justify-between px-4 py-6 sm:px-8 sm:py-8 lg:px-12 lg:py-10">
        <div className="mx-auto w-full max-w-[440px]">
          <AuthHeader />
        </div>

        <main
          id="auth-main"
          tabIndex={-1}
          className="mx-auto my-8 flex w-full max-w-[440px] flex-1 flex-col justify-center outline-none lg:my-10"
        >
          {children}
        </main>

        <div className="mx-auto w-full max-w-[440px]">
          <p className="type-caption text-muted-foreground">
            &copy; {new Date().getFullYear()} Ruumivo. All rights reserved.
          </p>
        </div>
      </div>

      <aside
        aria-label="Ruumivo interior design showcase"
        className="relative hidden overflow-hidden border-l border-border bg-primary lg:flex lg:min-h-screen lg:flex-col lg:justify-end"
      >
        <Image
          src="/images/cta/dream-home-sunlit.jpg"
          alt="Sunlit modern living room with tall oak timber windows, natural linen drapes, solid wood lounge seating, handwoven textures, and indoor olive greenery"
          fill
          priority
          sizes="52vw"
          className="object-cover"
        />

        <div
          aria-hidden="true"
          className="absolute inset-0 bg-gradient-to-t from-foreground/85 via-foreground/30 to-foreground/10"
        />

        <div className="relative z-10 p-10 xl:p-14">
          <div className="max-w-lg space-y-3">
            <p className="font-serif text-3xl leading-snug font-medium tracking-[-0.015em] text-primary-foreground xl:text-[2.25rem]">
              &ldquo;Beautiful spaces begin with a little imagination.&rdquo;
            </p>
            <p className="type-body text-secondary">
              Reimagine your space. Redefine your home.
            </p>
          </div>
        </div>
      </aside>
    </div>
  );
}
