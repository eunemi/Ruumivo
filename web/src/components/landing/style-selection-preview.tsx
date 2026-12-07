import Image from "next/image";
import { STYLE_SELECTION_PREVIEW_DATA } from "@/data/how-it-works";
import { INTERIOR_STYLES } from "@/data/interior-styles";
import { cn } from "@/lib/cn";
import type { StyleSelectionPreviewData } from "@/types/how-it-works";
import type { InteriorStyle } from "@/types/interior-style";

export interface StyleSelectionPreviewProps {
  readonly data?: StyleSelectionPreviewData;
  readonly styles?: ReadonlyArray<InteriorStyle>;
}

/**
 * Illustrative Step 02 preview displaying style thumbnails, palette swatches, and INR budget pills.
 */
export function StyleSelectionPreview({
  data = STYLE_SELECTION_PREVIEW_DATA,
  styles = INTERIOR_STYLES,
}: StyleSelectionPreviewProps) {
  const previewStyles = data.styleSlugs
    .map((slug) => styles.find((item) => item.slug === slug))
    .filter((item): item is InteriorStyle => item !== undefined);

  const selectedStyleName =
    previewStyles.find((item) => item.slug === data.selectedSlug)?.name ??
    "Modern Indian";

  return (
    <div
      aria-label="Illustrative style and budget customization preview"
      className="flex flex-col rounded-2xl border border-border bg-surface p-3.5 shadow-[var(--shadow-subtle)]"
    >
      <div className="flex min-h-[14rem] w-full flex-col justify-between gap-3 rounded-xl border border-border bg-background p-3 lg:aspect-[4/3]">
        {/* Style thumbnail selector */}
        <div className="space-y-2">
          <p className="font-sans text-[11px] font-semibold tracking-[0.06em] text-muted-foreground uppercase">
            Interior Style
          </p>
          <div className="grid grid-cols-3 gap-2">
            {previewStyles.map((style) => {
              const isSelected = style.slug === data.selectedSlug;
              return (
                <div
                  key={style.id}
                  className={cn(
                    "overflow-hidden rounded-lg border bg-surface p-1",
                    isSelected
                      ? "border-primary ring-1 ring-primary"
                      : "border-border",
                  )}
                >
                  <div className="relative aspect-[4/3] w-full overflow-hidden rounded">
                    <Image
                      src={style.imageSrc}
                      alt={style.name}
                      fill
                      sizes="110px"
                      className="object-cover"
                    />
                  </div>
                  <p className="mt-1 truncate text-center font-sans text-[11px] font-medium text-foreground">
                    {style.name}
                  </p>
                </div>
              );
            })}
          </div>
        </div>

        {/* Palette & INR Budget row */}
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
          <div className="space-y-1.5">
            <p className="font-sans text-[11px] font-semibold tracking-[0.06em] text-muted-foreground uppercase">
              Palette
            </p>
            <div className="flex items-center gap-1.5">
              {data.paletteSwatches.map((swatch) => (
                <span
                  key={swatch.label}
                  title={swatch.label}
                  aria-label={swatch.label}
                  className={cn("h-5 w-5 rounded-full", swatch.colorClass)}
                />
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <p className="font-sans text-[11px] font-semibold tracking-[0.06em] text-muted-foreground uppercase">
              Budget
            </p>
            <div className="flex flex-wrap items-center gap-1">
              {data.budgetOptions.map((amount) => {
                const isSelected = amount === data.selectedBudget;
                return (
                  <span
                    key={amount}
                    className={cn(
                      "rounded-md border px-1.5 py-0.5 font-sans text-[11px] font-medium tabular-nums",
                      isSelected
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-surface text-foreground",
                    )}
                  >
                    {amount}
                  </span>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      <div className="mt-3 flex min-h-14 items-center justify-between gap-2 rounded-xl border border-border bg-background px-3 py-2">
        <span className="truncate font-sans text-xs font-medium text-foreground">
          Selected: {selectedStyleName}
        </span>
        <span className="shrink-0 type-caption tabular-nums text-primary font-semibold">
          {data.selectedBudget}
        </span>
      </div>
    </div>
  );
}
