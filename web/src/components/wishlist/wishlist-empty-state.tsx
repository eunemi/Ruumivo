import Link from "next/link";
import { buttonVariants } from "@/components/ui";

export interface WishlistEmptyStateProps {
  readonly title?: string;
  readonly description?: string;
}

export function WishlistEmptyState({
  title = "No saved furniture yet",
  description = "Tap the heart button on any catalogue piece, search result, or room recommendation to keep it here for comparison and budgeting.",
}: WishlistEmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-border bg-background/60 px-6 py-12 text-center">
      <p className="type-h4 text-foreground">{title}</p>
      <p className="type-body-sm max-w-md text-muted-foreground">{description}</p>
      <Link
        href="/furniture"
        className={buttonVariants({
          variant: "primary",
          size: "sm",
          className: "mt-1 rounded-[4px]",
        })}
      >
        Browse Furniture Catalogue
      </Link>
    </div>
  );
}
