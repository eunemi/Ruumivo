import Image from "next/image";
import { Badge } from "@/components/ui";
import { ROOM_TRANSFORMATION_PREVIEW_DATA } from "@/data/how-it-works";
import type { RoomTransformationPreviewData } from "@/types/how-it-works";

export interface RoomTransformationPreviewProps {
  readonly data?: RoomTransformationPreviewData;
}

/**
 * Illustrative Step 03 preview presenting the redesigned room and matched furniture indicators.
 */
export function RoomTransformationPreview({
  data = ROOM_TRANSFORMATION_PREVIEW_DATA,
}: RoomTransformationPreviewProps) {
  return (
    <div
      aria-label="Illustrative AI room transformation preview"
      className="flex flex-col rounded-2xl border border-border bg-surface p-3.5 shadow-[var(--shadow-subtle)]"
    >
      <div className="relative aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-secondary">
        <Image
          src={data.imageSrc}
          alt={data.imageAlt}
          fill
          sizes="(min-width: 1280px) 360px, (min-width: 1024px) 28vw, 92vw"
          className="object-cover"
        />

        <div className="pointer-events-none absolute top-2.5 left-2.5">
          <Badge variant="primary">{data.badgeLabel}</Badge>
        </div>

        <div className="pointer-events-none absolute inset-x-2.5 bottom-2.5 flex flex-wrap gap-1.5">
          {data.furnitureTags.map((tag) => (
            <span
              key={tag}
              className="rounded-full border border-border bg-surface px-2.5 py-0.5 font-sans text-[11px] font-medium text-foreground shadow-[var(--shadow-subtle)]"
            >
              {tag}
            </span>
          ))}
        </div>
      </div>

      <div className="mt-3 flex min-h-14 items-center justify-between gap-2 rounded-xl border border-border bg-background px-3 py-2">
        <span className="truncate font-sans text-xs font-medium text-foreground">
          {data.styleLabel}
        </span>
        <span className="shrink-0 type-caption tabular-nums text-muted-foreground">
          {data.furnitureTags.length} pieces
        </span>
      </div>
    </div>
  );
}
