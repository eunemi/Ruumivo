import Image from "next/image";
import { ROOM_UPLOAD_PREVIEW_DATA } from "@/data/how-it-works";
import type { RoomUploadPreviewData } from "@/types/how-it-works";

export interface RoomUploadPreviewProps {
  readonly data?: RoomUploadPreviewData;
}

/**
 * Dark-studio Step 01 preview showing a room photograph prepared inside a hairline upload frame.
 */
export function RoomUploadPreview({
  data = ROOM_UPLOAD_PREVIEW_DATA,
}: RoomUploadPreviewProps) {
  return (
    <div
      aria-label="Illustrative room upload preview"
      className="flex flex-col gap-3"
    >
      <div className="relative aspect-[4/3] w-full rounded-[4px] border border-dashed border-background/28 bg-foreground/40 p-1.5">
        <div className="relative h-full w-full overflow-hidden rounded-[2px] bg-foreground">
          <Image
            src={data.imageSrc}
            alt={data.imageAlt}
            fill
            sizes="(min-width: 1280px) 360px, (min-width: 1024px) 28vw, 92vw"
            className="object-cover"
          />
          <div className="pointer-events-none absolute inset-x-3 bottom-3 flex items-center gap-2 rounded-[3px] border border-background/15 bg-foreground/82 px-3 py-2 backdrop-blur-sm">
            <span
              aria-hidden="true"
              className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[2px] bg-accent/20 text-accent"
            >
              <svg width="14" height="14" viewBox="0 0 16 16" fill="none">
                <path
                  d="M8 10.5V3.5M8 3.5L5 6.5M8 3.5L11 6.5M3 11.5V12.5C3 13.0523 3.44772 13.5 4 13.5H12C12.5523 13.5 13 13.0523 13 12.5V11.5"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </span>
            <span className="font-sans text-xs font-medium text-background">
              {data.uploadLabel}
            </span>
          </div>
        </div>
      </div>

      <div className="flex min-h-11 items-center justify-between gap-2 border-t border-background/12 pt-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <span
            aria-hidden="true"
            className="inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-accent"
          />
          <span className="truncate font-sans text-xs font-medium text-background/90">
            {data.fileName}
          </span>
        </div>
        <span className="shrink-0 type-caption tabular-nums text-background/60">
          {data.fileMeta}
        </span>
      </div>
    </div>
  );
}
