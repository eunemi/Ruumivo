import Image from "next/image";
import { ROOM_TRANSFORMATION_PREVIEW_DATA } from "@/data/how-it-works";
import type { RoomTransformationPreviewData } from "@/types/how-it-works";

export interface RoomTransformationPreviewProps {
  readonly data?: RoomTransformationPreviewData;
}

/**
 * Dark-studio Step 03 preview presenting the redesigned room and matched furniture notes.
 */
export function RoomTransformationPreview({
  data = ROOM_TRANSFORMATION_PREVIEW_DATA,
}: RoomTransformationPreviewProps) {
  return (
    <div
      aria-label="Illustrative AI room transformation preview"
      className="flex flex-col gap-3"
    >
      <div className="relative aspect-[4/3] w-full overflow-hidden rounded-[4px] border border-background/15 bg-foreground">
        <Image
          src={data.imageSrc}
          alt={data.imageAlt}
          fill
          sizes="(min-width: 1280px) 360px, (min-width: 1024px) 28vw, 92vw"
          className="object-cover"
        />

        <span className="pointer-events-none absolute top-2.5 left-2.5 rounded-[2px] bg-primary/92 px-2.5 py-1 font-sans text-[10px] font-semibold tracking-[0.12em] text-primary-foreground uppercase backdrop-blur-sm">
          {data.badgeLabel}
        </span>

        <div className="pointer-events-none absolute inset-x-2.5 bottom-2.5 flex flex-wrap gap-1.5">
          {data.furnitureTags.map((tag) => (
            <span
              key={tag}
              className="rounded-[2px] border border-background/18 bg-foreground/82 px-2 py-0.5 font-sans text-[10px] font-medium text-background backdrop-blur-sm"
            >
              {tag}
            </span>
          ))}
        </div>
      </div>

      <div className="flex min-h-11 items-center justify-between gap-2 border-t border-background/12 pt-2.5">
        <span className="truncate font-sans text-xs font-medium text-background/90">
          {data.styleLabel}
        </span>
        <span className="shrink-0 type-caption tabular-nums text-background/60">
          {data.furnitureTags.length} pieces
        </span>
      </div>
    </div>
  );
}
