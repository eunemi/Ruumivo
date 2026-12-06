import { Badge, BeforeAfterSlider } from "@/components/ui";
import type { RoomTransformation } from "@/types/transformation";

export interface TransformationCardProps {
  readonly transformation: RoomTransformation;
}

/**
 * Displays a single room transformation with an independent before/after slider and metadata.
 */
export function TransformationCard({
  transformation,
}: TransformationCardProps) {
  return (
    <article className="flex flex-col overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow-subtle)]">
      <div className="p-3 pb-0 sm:p-4 sm:pb-0">
        <BeforeAfterSlider
          beforeSrc={transformation.beforeImageSrc}
          afterSrc={transformation.afterImageSrc}
          beforeAlt={transformation.beforeImageAlt}
          afterAlt={transformation.afterImageAlt}
          ariaLabel={`${transformation.title} before and after comparison`}
          className="rounded-xl"
        />
      </div>

      <div className="flex flex-1 flex-col justify-between gap-4 p-5 sm:p-6">
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="type-label text-primary">
                {transformation.roomType}
              </span>
              <span aria-hidden="true" className="text-border-strong">
                ·
              </span>
              <span className="type-body-sm font-medium text-foreground">
                {transformation.interiorStyle}
              </span>
            </div>

            <Badge variant="neutral">{transformation.previewLabel}</Badge>
          </div>

          <h3 className="type-h4 text-foreground">{transformation.title}</h3>

          <p className="type-body-sm text-muted-foreground">
            {transformation.description}
          </p>
        </div>
      </div>
    </article>
  );
}
