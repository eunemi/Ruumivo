import { Card } from "@/components/ui";

export default function RoomWorkspaceLoading() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading room workspace">
      <div className="space-y-2 border-b border-border pb-6">
        <div className="h-4 w-44 animate-pulse rounded bg-secondary" />
        <div className="h-9 w-72 animate-pulse rounded bg-secondary" />
        <div className="h-4 w-80 animate-pulse rounded bg-secondary" />
      </div>
      <div className="h-12 w-full animate-pulse rounded-xl bg-secondary" />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card padding="md" elevation="none" className="h-48 animate-pulse bg-surface" />
        <Card padding="md" elevation="none" className="h-48 animate-pulse bg-surface" />
        <Card padding="md" elevation="none" className="h-48 animate-pulse bg-surface" />
        <Card padding="md" elevation="none" className="h-48 animate-pulse bg-surface" />
      </div>
    </div>
  );
}
