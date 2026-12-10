"use client";

import Link from "next/link";
import { FormError } from "@/components/auth/form-error";
import { Button, buttonVariants, Container } from "@/components/ui";

interface ProtectedErrorProps {
  readonly error: Error & { readonly digest?: string };
  readonly reset: () => void;
}

/**
 * Graceful error boundary for protected routes so upstream Supabase service outages
 * render safe recovery controls instead of misdirecting users as signed out or leaking internals.
 */
export default function ProtectedRouteError({ reset }: ProtectedErrorProps) {
  return (
    <div className="min-h-screen bg-background py-16 text-foreground">
      <Container size="narrow">
        <div className="mx-auto max-w-lg space-y-6 rounded-2xl border border-border bg-surface p-8 shadow-[var(--shadow-subtle)]">
          <div className="space-y-2">
            <p className="type-label text-primary">SESSION CHECK UNAVAILABLE</p>
            <h1 className="type-h2 text-foreground">
              Unable to verify your session right now.
            </h1>
            <p className="type-body-sm text-muted-foreground">
              The authentication service could not be reached. Your session
              state was not cleared, and no protected data was displayed.
            </p>
          </div>

          <FormError message="Please retry in a moment or return to the public homepage." />

          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" size="md" onClick={reset}>
              Try Again
            </Button>
            <Link
              href="/"
              className={buttonVariants({ variant: "outline", size: "md" })}
            >
              Back to Home
            </Link>
          </div>
        </div>
      </Container>
    </div>
  );
}
