import Link from "next/link";
import { buttonVariants } from "@/components/ui";

export function CatalogueGridSkeleton({
  count = 8,
}: {
  readonly count?: number;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-label="Loading furniture catalogue"
      className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4"
    >
      <span className="sr-only">Loading furniture products…</span>
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          aria-hidden="true"
          className="overflow-hidden rounded-xl border border-border bg-surface"
        >
          <div className="aspect-[4/3] w-full animate-pulse bg-secondary" />
          <div className="space-y-3 p-4">
            <div className="h-3 w-20 animate-pulse rounded bg-secondary" />
            <div className="h-5 w-3/4 animate-pulse rounded bg-secondary" />
            <div className="h-4 w-1/2 animate-pulse rounded bg-secondary" />
            <div className="h-9 w-full animate-pulse rounded bg-secondary" />
          </div>
        </div>
      ))}
    </div>
  );
}

export interface CatalogueNoticeStateProps {
  readonly eyebrow: string;
  readonly title: string;
  readonly description: string;
  readonly retryHref?: string;
  readonly secondaryHref?: string;
  readonly secondaryLabel?: string;
  readonly tone?: "empty" | "unavailable";
}

/**
 * Honest empty / unconfigured / service-unavailable state.
 * Never replaces missing or failed catalogue responses with fictional items.
 */
export function CatalogueNoticeState({
  eyebrow,
  title,
  description,
  retryHref,
  secondaryHref,
  secondaryLabel,
  tone = "empty",
}: CatalogueNoticeStateProps) {
  return (
    <div
      role={tone === "unavailable" ? "alert" : "status"}
      className="rounded-xl border border-border bg-surface px-6 py-12 text-center shadow-[var(--shadow-subtle)] sm:px-10"
    >
      <p className="type-label text-primary">{eyebrow}</p>
      <h2 className="type-h3 mt-2 text-foreground">{title}</h2>
      <p className="type-body mx-auto mt-3 max-w-xl text-muted-foreground">
        {description}
      </p>
      {retryHref || (secondaryHref && secondaryLabel) ? (
        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          {retryHref ? (
            <a
              href={retryHref}
              className={buttonVariants({
                variant: "primary",
                size: "md",
                className: "rounded-[4px]",
              })}
            >
              Try Again
            </a>
          ) : null}
          {secondaryHref && secondaryLabel ? (
            <Link
              href={secondaryHref}
              className={buttonVariants({
                variant: "outline",
                size: "md",
                className: "rounded-[4px]",
              })}
            >
              {secondaryLabel}
            </Link>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
