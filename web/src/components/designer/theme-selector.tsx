import { Badge } from "@/components/ui";

/**
 * Honest unavailable disclosure for theme selection.
 * FastAPI GenerationSubmitRequest uses extra="forbid" and does not yet accept a `theme` field,
 * so no active control silently discards user choices.
 */
export function ThemeSelector() {
  return (
    <div className="space-y-2 rounded-xl border border-border bg-secondary/40 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="type-body-sm font-semibold text-foreground">
          Mood &amp; Theme Presets
        </h3>
        <Badge variant="neutral">Not Yet Supported by API</Badge>
      </div>
      <p className="type-caption text-muted-foreground">
        Standalone mood presets (such as Bright &amp; Airy or Calm &amp; Minimal)
        are not yet part of the generation API contract. Use Interior Style,
        Color Palette, and Design Notes to guide the atmosphere.
      </p>
    </div>
  );
}
