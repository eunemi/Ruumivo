import { Card } from "@/components/ui";

export default function DesignerEntryLoading() {
  return (
    <div aria-busy="true" aria-live="polite" className="space-y-8">
      <span className="sr-only">Loading your rooms...</span>
      <div className="space-y-3 border-b border-border pb-6">
        <div className="h-3 w-32 animate-pulse rounded bg-secondary" />
        <div className="h-10 w-80 max-w-full animate-pulse rounded-lg bg-secondary" />
        <div className="h-5 w-96 max-w-full animate-pulse rounded bg-secondary" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {[0, 1, 2].map((idx) => (
          <Card key={idx} padding="md" elevation="none" className="space-y-4 bg-surface">
            <div className="h-5 w-24 animate-pulse rounded-full bg-secondary" />
            <div className="h-6 w-40 animate-pulse rounded bg-secondary" />
            <div className="h-10 w-full animate-pulse rounded-lg bg-secondary" />
          </Card>
        ))}
      </div>
    </div>
  );
}
