import { Card } from "@/components/ui";

export default function RoomDesignerLoading() {
  return (
    <div aria-busy="true" aria-live="polite" className="space-y-8">
      <span className="sr-only">Loading AI Room Designer workspace...</span>

      <div className="space-y-3 border-b border-border pb-6">
        <div className="h-3 w-36 animate-pulse rounded bg-secondary" />
        <div className="h-10 w-72 max-w-full animate-pulse rounded-lg bg-secondary" />
        <div className="h-5 w-96 max-w-full animate-pulse rounded bg-secondary" />
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <Card padding="md" elevation="sm" className="space-y-4 bg-surface lg:col-span-5">
          <div className="aspect-[4/3] w-full animate-pulse rounded-xl bg-secondary" />
          <div className="h-11 w-full animate-pulse rounded-lg bg-secondary" />
        </Card>
        <Card padding="md" elevation="sm" className="space-y-5 bg-surface lg:col-span-7">
          <div className="h-6 w-48 animate-pulse rounded bg-secondary" />
          <div className="grid gap-3 sm:grid-cols-2">
            {[0, 1, 2, 3].map((idx) => (
              <div key={idx} className="h-28 animate-pulse rounded-xl bg-secondary" />
            ))}
          </div>
          <div className="h-24 w-full animate-pulse rounded-xl bg-secondary" />
          <div className="h-12 w-full animate-pulse rounded-lg bg-secondary" />
        </Card>
      </div>
    </div>
  );
}
