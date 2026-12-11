import Link from "next/link";
import { ArrowRightIcon } from "@/components/dashboard/dashboard-icons";
import { StyleCard } from "@/components/landing/style-card";
import { buttonVariants } from "@/components/ui";
import type { InteriorStyle } from "@/types/interior-style";

export interface InspirationSectionProps {
  readonly styles: ReadonlyArray<InteriorStyle>;
}

/**
 * Curated interior style discovery strip reusing approved landing StyleCard photography.
 */
export function InspirationSection({ styles }: InspirationSectionProps) {
  return (
    <section aria-labelledby="inspiration-heading" className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div className="space-y-1">
          <h2 id="inspiration-heading" className="type-h2 text-foreground">
            Find Your Inspiration
          </h2>
          <p className="type-body-sm text-muted-foreground">
            Explore interior directions tailored for Indian architecture and
            modern calm living.
          </p>
        </div>

        <Link
          href="/#explore-styles"
          className={buttonVariants({ variant: "outline", size: "sm" })}
        >
          <span>All Styles</span>
          <ArrowRightIcon />
        </Link>
      </div>

      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
        {styles.map((style) => (
          <StyleCard key={style.id} style={style} href="/#explore-styles" />
        ))}
      </div>
    </section>
  );
}
