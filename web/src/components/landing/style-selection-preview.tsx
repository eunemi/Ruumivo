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
 * Dark-studio Step 02 preview displaying style plates, material swatches, and INR budget tiers.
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
      className="flex flex-col gap-3"
    >
      <div className="flex min-h-[14rem] w-full flex-col justify-between gap-4 rounded-[4px] border border-background/14 bg-foreground/45 p-3.5 lg:aspect-[4/3]">
        {/* Style thumbnail selector */}
        <div className="space-y-2.5">
          <p className="type-index text-[10px] text-background/60">
            Interior Style
          </p>
          <div className="grid grid-cols-3 gap-2">
            {previewStyles.map((style) => {
              const isSelected = style.slug === data.selectedSlug;
              return (
                <div
                  key={style.id}
                  className={cn(
                    "overflow-hidden rounded-[3px] border p-1 transition-colors",
                    isSelected
                      ? "border-accent bg-accent/12"
                      : "border-background/12 bg-background/5",
                  )}
                >
                  <div className="relative aspect-[4/3] w-full overflow-hidden rounded-[2px]">
                    <Image
                      src={style.imageSrc}
                      alt={style.name}
                      fill
                      sizes="110px"
                      className="object-cover"
                    />
                  </div>
                  <p className="mt-1.5 truncate text-center font-sans text-[10px] font-medium text-background/90">
                    {style.name}
                  </p>
                </div>
              );
            })}
          </div>
        </div>

        {/* Palette & INR Budget row */}
        <div className="grid grid-cols-1 gap-3 border-t border-background/10 pt-3 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
          <div className="space-y-1.5">
            <p className="type-index text-[10px] text-background/60">
              Palette
            </p>
            <div className="flex items-center gap-1.5">
              {data.paletteSwatches.map((swatch) => (
                <span
                  key={swatch.label}
                  title={swatch.label}
                  aria-label={swatch.label}
                  className={cn(
                    "h-5 w-5 rounded-full ring-1 ring-background/25",
                    swatch.colorClass,
                  )}
                />
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <p className="type-index text-[10px] text-background/60">
              Budget
            </p>
            <div className="flex flex-wrap items-center gap-1">
              {data.budgetOptions.map((amount) => {
                const isSelected = amount === data.selectedBudget;
                return (
                  <span
                    key={amount}
                    className={cn(
                      "rounded-[2px] border px-1.5 py-0.5 font-sans text-[10px] font-medium tabular-nums",
                      isSelected
                        ? "border-accent bg-accent text-foreground"
                        : "border-background/18 text-background/80",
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

      <div className="flex min-h-11 items-center justify-between gap-2 border-t border-background/12 pt-2.5">
        <span className="truncate font-sans text-xs font-medium text-background/90">
          Selected: {selectedStyleName}
        </span>
        <span className="shrink-0 type-caption font-semibold tabular-nums text-accent">
          {data.selectedBudget}
        </span>
      </div>
    </div>
  );
}
