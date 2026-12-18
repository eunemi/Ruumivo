"use client";

import { FormError } from "@/components/auth/form-error";
import { Button, Card } from "@/components/ui";

export interface ComparisonErrorStateProps {
  readonly title?: string;
  readonly message: string;
  readonly recoverable: boolean;
  readonly onRetry?: () => void;
}

export function ComparisonErrorState({
  title = "Comparison Unavailable",
  message,
  recoverable,
  onRetry,
}: ComparisonErrorStateProps) {
  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <FormError title={title} message={message} />
      {recoverable && onRetry ? (
        <div>
          <Button variant="outline" size="sm" onClick={onRetry}>
            Retry Loading Comparison
          </Button>
        </div>
      ) : null}
    </Card>
  );
}
