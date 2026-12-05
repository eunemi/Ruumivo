import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import type { InteriorStyle } from "@/types/interior-style";

export interface StyleCardProps {
  readonly style: InteriorStyle;
  readonly href?: string;
  readonly className?: string;
}

function CardSurface({
  style,
}: {
  readonly style: InteriorStyle;
}): ReactNode {
  return (
    <>
      <div className="relative aspect-[4/3] w-full overflow-hidden bg-secondary">
        <Image
          src={style.imageSrc}
          alt={style.imageAlt}
          fill
          sizes="(min-width: 1280px) 384px, (min-width: 1024px) 30vw, (min-width: 640px) 46vw, 100vw"
          className="object-cover transition-transform duration-300 ease-out group-hover:scale-[1.03]"
        />
      </div>

      <div className="flex items-start justify-between gap-4 p-5 sm:p-6">
        <div className="space-y-1.5 text-left">
          <h3 className="font-serif text-xl font-medium leading-snug tracking-[-0.01em] text-foreground">
            {style.name}
          </h3>
          <p className="type-body-sm text-muted-foreground">
            {style.description}
          </p>
        </div>

        <span
          aria-hidden="true"
          className={cn(
            "mt-0.5 inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border bg-background text-foreground transition-colors duration-150",
            "group-hover:border-primary group-hover:bg-primary group-hover:text-primary-foreground",
          )}
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 16 16"
            fill="none"
            className="transition-transform duration-150 group-hover:translate-x-0.5"
          >
            <path
              d="M3.5 8H12.5M8.5 4L12.5 8L8.5 12"
              stroke="currentColor"
              strokeWidth="1.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
      </div>
    </>
  );
}

/**
 * Editorial interior style card displaying photography, style name, subtitle, and explore indicator.
 * Renders a non-navigating pending button until style detail routes are implemented.
 */
export function StyleCard({ style, href, className }: StyleCardProps) {
  const sharedClasses = cn(
    "group block w-full overflow-hidden rounded-2xl border border-border bg-surface text-left transition-colors duration-150",
    "hover:border-primary/45 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
    className,
  );

  return (
    <article className="h-full">
      {href ? (
        <Link href={href} className={sharedClasses}>
          <CardSurface style={style} />
        </Link>
      ) : (
        <button
          type="button"
          aria-disabled="true"
          data-style-slug={style.slug}
          data-route-status="pending"
          title={`${style.name} style details coming in a later phase`}
          className={cn(sharedClasses, "cursor-default")}
        >
          <CardSurface style={style} />
        </button>
      )}
    </article>
  );
}
