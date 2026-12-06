import Image from "next/image";
import { ROOM_UPLOAD_PREVIEW_DATA } from "@/data/how-it-works";
import type { RoomUploadPreviewData } from "@/types/how-it-works";

export interface RoomUploadPreviewProps {
  readonly data?: RoomUploadPreviewData;
}

/**
 * Illustrative Step 01 preview showing a static room photo inside a dashed upload frame.
 */
export function RoomUploadPreview({
  data = ROOM_UPLOAD_PREVIEW_DATA,
}: RoomUploadPreviewProps) {
  return (
    <div
      aria-label="Illustrative room upload preview"
      className="flex flex-col rounded-2xl border border-border bg-surface p-3.5 shadow-[var(--shadow-subtle)]"
    >
      <div className="relative aspect-[4/3] w-full rounded-xl border border-dashed border-border-strong bg-background p-1.5">
        <div className="relative h-full w-full overflow-hidden rounded-lg bg-secondary">
          <Image
            src={data.imageSrc}
            alt={data.imageAlt}
            fill
            sizes="(min-width: 1280px) 360px, (min-width: 1024px) 28vw, 92vw"
            className="object-cover"
          />
          <div className="pointer-events-none absolute inset-x-3 bottom-3 flex items-center gap-2 rounded-lg border border-border bg-surface px-3 py-2 shadow-[var(--shadow-subtle)]">
            <span
              aria-hidden="true"
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-secondary text-primary"
            >
              <svg width="15" height="15" viewBox="0 0 16 16" fill="none">
                <path
                  d="M8 10.5V3.5M8 3.5L5 6.5M8 3.5L11 6.5M3 11.5V12.5C3 13.0523 3.44772 13.5 4 13.5H12C12.5523 13.5 13 13.0523 13 12.5V11.5"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </span>
            <span className="font-sans text-xs font-semibold text-foreground">
              {data.uploadLabel}
            </span>
          </div>
        </div>
      </div>

      <div className="mt-3 flex min-h-14 items-center justify-between gap-2 rounded-xl border border-border bg-background px-3 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <span
            aria-hidden="true"
            className="inline-block h-2 w-2 shrink-0 rounded-full bg-primary"
          />
          <span className="truncate font-sans text-xs font-medium text-foreground">
            {data.fileName}
          </span>
        </div>
        <span className="shrink-0 type-caption tabular-nums text-muted-foreground">
          {data.fileMeta}
        </span>
      </div>
    </div>
  );
}
