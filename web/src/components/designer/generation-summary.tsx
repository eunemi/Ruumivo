import { Card } from "@/components/ui";
import {
  getRoomTypeLabel,
  REDESIGN_INTENSITY_OPTIONS,
  VARIATION_MODE_OPTIONS,
} from "@/lib/designer/constants";
import type {
  ColorPalettePreference,
  DesignerCurrency,
  DesignerStyleOption,
  RedesignIntensity,
  RoomType,
  VariationMode,
} from "@/types/designer";

export interface GenerationSummaryProps {
  readonly roomName: string;
  readonly roomType: RoomType;
  readonly selectedStyle: DesignerStyleOption | null;
  readonly variationMode: VariationMode;
  readonly variationCount: number;
  readonly selectedVariationStyles: ReadonlyArray<DesignerStyleOption>;
  readonly colorPalette: ColorPalettePreference | null;
  readonly selectedPaletteName: string | null;
  readonly budgetMin: string;
  readonly budgetMax: string;
  readonly currency: DesignerCurrency;
  readonly redesignIntensity: RedesignIntensity;
}

/**
 * Concise pre-submission configuration summary omitting fabricated prices, credits, or ETAs.
 */
export function GenerationSummary({
  roomName,
  roomType,
  selectedStyle,
  variationMode,
  variationCount,
  selectedVariationStyles,
  colorPalette,
  selectedPaletteName,
  budgetMin,
  budgetMax,
  currency,
  redesignIntensity,
}: GenerationSummaryProps) {
  const intensityLabel =
    REDESIGN_INTENSITY_OPTIONS.find((opt) => opt.value === redesignIntensity)
      ?.label ?? "Balanced Makeover";
  const modeLabel =
    VARIATION_MODE_OPTIONS.find((opt) => opt.value === variationMode)?.label ??
    "Single Design";
  const styleSummary =
    variationMode === "different_styles"
      ? selectedVariationStyles.length > 0
        ? selectedVariationStyles.map((s) => s.name).join(", ")
        : "Not selected"
      : selectedStyle
        ? selectedStyle.name
        : "Not selected";
  const effectiveCount = variationMode === "single" ? 1 : variationCount;

  const budgetDisplay = (() => {
    const min = budgetMin.trim();
    const max = budgetMax.trim();
    if (!min && !max) {
      return "Not specified";
    }
    if (min && max) {
      return `${currency} ${min} – ${currency} ${max}`;
    }
    if (min) {
      return `From ${currency} ${min}`;
    }
    return `Up to ${currency} ${max}`;
  })();

  const paletteDisplay = selectedPaletteName
    ? selectedPaletteName
    : colorPalette?.primary_color
      ? `Custom (${colorPalette.primary_color})`
      : "Style default";

  return (
    <Card padding="md" elevation="none" className="space-y-3 bg-secondary/45">
      <h3 className="type-h4 text-foreground">Request Summary</h3>

      <dl className="grid gap-x-4 gap-y-2.5 text-sm sm:grid-cols-2">
        <div>
          <dt className="type-caption text-muted-foreground">Room</dt>
          <dd className="font-medium text-foreground">
            {roomName} ({getRoomTypeLabel(roomType)})
          </dd>
        </div>
        <div>
          <dt className="type-caption text-muted-foreground">Interior Style</dt>
          <dd className="font-medium text-foreground">{styleSummary}</dd>
        </div>
        <div>
          <dt className="type-caption text-muted-foreground">Color Palette</dt>
          <dd className="font-medium text-foreground">{paletteDisplay}</dd>
        </div>
        <div>
          <dt className="type-caption text-muted-foreground">Budget Range</dt>
          <dd className="font-medium text-foreground tabular-nums">
            {budgetDisplay}
          </dd>
        </div>
        <div>
          <dt className="type-caption text-muted-foreground">
            Redesign Intensity
          </dt>
          <dd className="font-medium text-foreground">{intensityLabel}</dd>
        </div>
        <div>
          <dt className="type-caption text-muted-foreground">Output Count</dt>
          <dd className="font-medium text-foreground tabular-nums">
            {effectiveCount} {effectiveCount === 1 ? "concept" : "concepts"} ({modeLabel})
          </dd>
        </div>
      </dl>

      <p className="type-caption border-t border-border pt-3 text-muted-foreground">
        Pricing, remaining credits, and completion time estimates are not
        displayed until live billing and provider telemetry are enabled.
      </p>
    </Card>
  );
}
