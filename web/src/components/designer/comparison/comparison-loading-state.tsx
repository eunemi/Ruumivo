import { Card } from "@/components/ui";

export function ComparisonLoadingState() {
  return (
    <Card
      padding="md"
      elevation="sm"
      aria-busy="true"
      aria-live="polite"
      className="space-y-4 bg-surface"
    >
      <span className="sr-only">
        Loading original photograph revision and generated design comparison...
      </span>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="h-7 w-56 animate-pulse rounded bg-secondary" />
        <div className="h-9 w-64 max-w-full animate-pulse rounded-xl bg-secondary" />
      </div>
      <div className="aspect-[4/3] w-full animate-pulse rounded-2xl bg-secondary" />
      <div className="h-12 w-full animate-pulse rounded-xl bg-secondary" />
      <div className="grid gap-3 sm:grid-cols-3">
        {[0, 1, 2].map((idx) => (
          <div key={idx} className="h-14 animate-pulse rounded-xl bg-secondary" />
        ))}
      </div>
    </Card>
  );
}
