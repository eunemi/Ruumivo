import { ComparisonLoadingState } from "@/components/designer/comparison/comparison-loading-state";

export default function DesignComparisonLoading() {
  return (
    <div className="space-y-6">
      <div className="space-y-3 border-b border-border pb-5">
        <div className="h-3 w-32 animate-pulse rounded bg-secondary" />
        <div className="h-10 w-80 max-w-full animate-pulse rounded-lg bg-secondary" />
      </div>
      <ComparisonLoadingState />
    </div>
  );
}
