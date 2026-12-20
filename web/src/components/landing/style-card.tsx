import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import type { InteriorStyle } from "@/types/interior-style";

export interface StyleCardProps {
  readonly style: InteriorStyle;
  readonly index?: number;
  readonly featured?: boolean;
  readonly href?: string;
  readonly className?: string;
}

function CardSurface({
  style,
  index = 0,
  featured = false,
}: {
  readonly style: InteriorStyle;
  readonly index: number;
  readonly featured: boolean;
}): ReactNode {
  const indexLabel = String(index + 1).padStart(2, "0");

  return (
    <div className="flex h-full flex-col">
      <div
        className={cn(
          "relative w-full overflow-hidden rounded-[4px] bg-secondary",
          featured
            ? "aspect-[4/3] lg:aspect-auto lg:h-[420px] xl:h-[460px]"
            : "aspect-[4/3] lg:aspect-auto lg:h-[420px] xl:h-[460px]",
        )}
      >
        <Image
          src={style.imageSrc}
          alt={style.imageAlt}
          fill
          sizes={
            featured
              ? "(min-width: 1280px) 740px, (min-width: 1024px) 58vw, 100vw"
              : "(min-width: 1280px) 520px, (min-width: 1024px) 40vw, 100vw"
          }
          className="object-cover transition-transform duration-700 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.04]"
        />
        <span
          aria-hidden="true"
          className="absolute top-3 left-3 rounded-[2px] bg-background/88 px-2 py-1 font-sans text-[10px] font-semibold tracking-[0.14em] text-foreground uppercase tabular-nums backdrop-blur-sm"
        >
          {indexLabel}
        </span>
      </div>

      <div className="mt-4 flex flex-1 items-start justify-between gap-4 border-t border-border pt-3.5 transition-colors duration-300 group-hover:border-primary/60">
        <div className="space-y-1 text-left">
          <div className="flex items-center gap-2.5">
            <span className="type-index text-primary">{style.category}</span>
            <span aria-hidden="true" className="h-px w-4 bg-border-strong/50" />
            <span className="type-index text-muted-foreground">
              Style {indexLabel}
            </span>
          </div>
          <h3 className="font-serif text-2xl leading-tight font-normal tracking-[-0.015em] text-foreground transition-colors duration-200 group-hover:text-primary sm:text-[1.65rem]">
            {style.name}
          </h3>
          <p className="type-body-sm max-w-md text-muted-foreground">
            {style.description}
          </p>
        </div>

        <span
          aria-hidden="true"
          className="mt-1 inline-flex h-8 w-8 shrink-0 items-center justify-center text-foreground/70 transition-all duration-300 group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-primary"
        >
          <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
            <path
              d="M5 13L13 5M6.5 5H13V11.5"
              stroke="currentColor"
              strokeWidth="1.4"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
      </div>
    </div>
  );
}

/**
 * Borderless gallery-monograph style plate with hairline typographic caption.
 * Renders a non-navigating pending button until style detail routes are implemented.
 */
export function StyleCard({
  style,
  index = 0,
  featured = false,
  href,
  className,
}: StyleCardProps) {
  const sharedClasses = cn(
    "group block h-full w-full text-left focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring",
    className,
  );

  return (
    <article className="h-full">
      {href ? (
        <Link href={href} className={sharedClasses}>
          <CardSurface style={style} index={index} featured={featured} />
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
          <CardSurface style={style} index={index} featured={featured} />
        </button>
      )}
    </article>
  );
}
