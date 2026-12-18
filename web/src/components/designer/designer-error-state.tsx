import Link from "next/link";
import { FormError } from "@/components/auth/form-error";
import { Button, Card, buttonVariants } from "@/components/ui";

export interface DesignerErrorStateProps {
  readonly eyebrow?: string;
  readonly title: string;
  readonly message: string;
  readonly primaryHref?: string;
  readonly primaryLabel?: string;
  readonly secondaryHref?: string;
  readonly secondaryLabel?: string;
  readonly onRetry?: () => void;
}

/**
 * Safe editorial error/not-found recovery state omitting internal traces or tenant existence details.
 */
export function DesignerErrorState({
  eyebrow = "AI ROOM DESIGNER",
  title,
  message,
  primaryHref = "/designer",
  primaryLabel = "Choose Another Room",
  secondaryHref = "/dashboard",
  secondaryLabel = "Back to Dashboard",
  onRetry,
}: DesignerErrorStateProps) {
  return (
    <Card padding="lg" elevation="sm" className="mx-auto max-w-xl space-y-6 bg-surface">
      <div className="space-y-2">
        <p className="type-label text-primary">{eyebrow}</p>
        <h1 className="type-h2 text-foreground">{title}</h1>
      </div>

      <FormError message={message} />

      <div className="flex flex-wrap items-center gap-3">
        {onRetry ? (
          <Button variant="primary" size="md" onClick={onRetry}>
            Try Again
          </Button>
        ) : (
          <Link
            href={primaryHref}
            className={buttonVariants({ variant: "primary", size: "md" })}
          >
            {primaryLabel}
          </Link>
        )}
        <Link
          href={secondaryHref}
          className={buttonVariants({ variant: "outline", size: "md" })}
        >
          {secondaryLabel}
        </Link>
      </div>
    </Card>
  );
}
