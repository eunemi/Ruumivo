import { Badge } from "@/components/ui";
import { formatComparisonTimestamp } from "@/lib/designer/comparison";
import { REDESIGN_INTENSITY_OPTIONS } from "@/lib/designer/constants";
import { getGeometryStatusPresentation } from "@/lib/designer/status-presentation";
import type { DesignComparisonResponse } from "@/types/comparison";

export interface DesignMetadataPanelProps {
  readonly roomName: string;
  readonly comparison: DesignComparisonResponse;
}

/**
 * Displays authorized design metadata strictly from API responses.
 * Never exposes internal prompts, storage paths, credentials, or unverified pricing.
 */
export function DesignMetadataPanel({
  roomName,
  comparison,
}: DesignMetadataPanelProps) {
  const { design, source_image: sourceImage, redesign_intensity: intensity } =
    comparison;
  const geomMeta = getGeometryStatusPresentation(
    design.geometry_validation_status,
  );
  const intensityLabel = intensity
    ? (REDESIGN_INTENSITY_OPTIONS.find((opt) => opt.value === intensity)
        ?.label ?? intensity)
    : null;

  return (
    <div className="space-y-3 rounded-xl border border-border bg-secondary/35 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="type-h4 text-foreground">Design Details</h3>
        <Badge variant={design.availability_status === "available" ? "success" : "warning"}>
          {design.availability_status === "available" ? "Available" : design.availability_status}
        </Badge>
        {geomMeta ? (
          <Badge variant={geomMeta.variant}>Geometry: {geomMeta.label}</Badge>
        ) : null}
        {design.is_simulated ? (
          <Badge variant="warning">Simulated Test Output</Badge>
        ) : null}
      </div>

      <dl className="grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-3">
        <div>
          <dt className="text-muted-foreground">Room</dt>
          <dd className="mt-0.5 font-medium text-foreground">{roomName}</dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Interior Style</dt>
          <dd className="mt-0.5 font-medium text-foreground">
            {design.interior_style ?? "Recorded style"}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Generated</dt>
          <dd className="mt-0.5 font-medium text-foreground tabular-nums">
            {formatComparisonTimestamp(design.created_at)}
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Source Photo Revision</dt>
          <dd className="mt-0.5 font-medium text-foreground tabular-nums">
            {sourceImage.version_number ? `Revision ${sourceImage.version_number} · ` : ""}
            <span className="font-mono text-[11px]">
              {sourceImage.version_id.slice(0, 8)}…
            </span>
          </dd>
        </div>
        <div>
          <dt className="text-muted-foreground">Generated Dimensions</dt>
          <dd className="mt-0.5 font-medium text-foreground tabular-nums">
            {design.width} × {design.height} px
          </dd>
        </div>
        {intensityLabel ? (
          <div>
            <dt className="text-muted-foreground">Redesign Intensity</dt>
            <dd className="mt-0.5 font-medium text-foreground">
              {intensityLabel}
            </dd>
          </div>
        ) : null}
      </dl>
    </div>
  );
}
