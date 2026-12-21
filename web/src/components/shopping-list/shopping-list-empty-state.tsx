import Link from "next/link";
import { buttonVariants } from "@/components/ui";

export interface ShoppingListEmptyStateProps {
  readonly title?: string;
  readonly description?: string;
}

export function ShoppingListEmptyState({
  title = "No shopping items yet",
  description = "Add products from the furniture catalogue, your wishlist, a room budget plan, or enter manual items to begin tracking purchases.",
}: ShoppingListEmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-border bg-background/60 px-6 py-12 text-center">
      <p className="type-h4 text-foreground">{title}</p>
      <p className="type-body-sm max-w-md text-muted-foreground">{description}</p>
      <Link
        href="/furniture"
        className={buttonVariants({ variant: "primary", size: "sm", className: "mt-1 rounded-[4px]" })}
      >
        Browse Furniture Catalogue
      </Link>
    </div>
  );
}
