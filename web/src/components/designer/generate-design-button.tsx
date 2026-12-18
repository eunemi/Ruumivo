"use client";

import { Button } from "@/components/ui";

export interface GenerateDesignButtonProps {
  readonly disabled: boolean;
  readonly isSubmitting: boolean;
  readonly disabledReason: string | null;
  readonly label?: string;
  readonly onClick: () => void;
}

/**
 * Primary generation trigger enforcing clear disabled explanations and double-click resistance.
 */
export function GenerateDesignButton({
  disabled,
  isSubmitting,
  disabledReason,
  label = "Generate My Design",
  onClick,
}: GenerateDesignButtonProps) {
  return (
    <div className="space-y-2">
      <Button
        variant="primary"
        size="lg"
        fullWidth
        disabled={disabled || isSubmitting}
        aria-busy={isSubmitting}
        onClick={onClick}
      >
        {isSubmitting ? "Submitting Request..." : label}
      </Button>
      {disabled && disabledReason ? (
        <p className="type-caption text-center text-muted-foreground">
          {disabledReason}
        </p>
      ) : null}
    </div>
  );
}
