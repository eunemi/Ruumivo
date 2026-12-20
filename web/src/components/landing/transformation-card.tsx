import { BeforeAfterSlider } from "@/components/ui";
import type { RoomTransformation } from "@/types/transformation";

export interface TransformationCardProps {
  readonly transformation: RoomTransformation;
  readonly index?: number;
}

/**
 * Borderless exhibition plate displaying a room transformation slider with hairline caption block.
 */
export function TransformationCard({
  transformation,
  index = 0,
}: TransformationCardProps) {
  const plateNumber = String(index + 1).padStart(2, "0");

  return (
    <article className="flex flex-col gap-4">
      <BeforeAfterSlider
        beforeSrc={transformation.beforeImageSrc}
        afterSrc={transformation.afterImageSrc}
        beforeAlt={transformation.beforeImageAlt}
        afterAlt={transformation.afterImageAlt}
        ariaLabel={`${transformation.title} before and after comparison`}
        className="rounded-[4px]"
      />

      <div className="space-y-2 border-t border-border pt-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="type-index text-accent">{plateNumber}</span>
            <span aria-hidden="true" className="h-px w-4 bg-border-strong/50" />
            <span className="type-index text-primary">
              {transformation.roomType}
            </span>
            <span aria-hidden="true" className="text-border-strong">
              ·
            </span>
            <span className="type-caption font-medium text-foreground">
              {transformation.interiorStyle}
            </span>
          </div>

          <span className="type-caption text-muted-foreground">
            {transformation.previewLabel}
          </span>
        </div>

        <h3 className="font-serif text-2xl leading-snug font-normal tracking-[-0.015em] text-foreground">
          {transformation.title}
        </h3>

        <p className="type-body-sm max-w-xl text-muted-foreground">
          {transformation.description}
        </p>
      </div>
    </article>
  );
}
