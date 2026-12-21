import type {
  MatchClassification,
  MatchExplanation,
  RecognitionRunDisplayStatus,
} from "../../types/furniture-recognition";

const SAFE_OBJECT_ID_RE = /^[a-zA-Z0-9_-]{1,64}$/;
const POSITIVE_DECIMAL_RE = /^(?:0|[1-9]\d{0,9})(?:\.\d{1,2})?$/;

export function isValidRecognizedObjectId(raw: string | undefined): boolean {
  return typeof raw === "string" && SAFE_OBJECT_ID_RE.test(raw);
}

export function normalizeBudgetFilterInput(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  if (!POSITIVE_DECIMAL_RE.test(trimmed)) {
    return null;
  }
  return trimmed;
}

export function isBudgetFilterValid(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) {
    return true;
  }
  return POSITIVE_DECIMAL_RE.test(trimmed);
}

export interface ClassificationMeta {
  readonly label: string;
  readonly badgeVariant: "success" | "accent" | "neutral" | "warning";
  readonly description: string;
}

/**
 * Honest non-exact classification labels (never claim exact product identification
 * or calibrated visual similarity percentages).
 */
export function getMatchClassificationMeta(
  classification: MatchClassification,
): ClassificationMeta {
  switch (classification) {
    case "strong_candidate":
      return {
        label: "Similar products · Strong attribute fit",
        badgeVariant: "success",
        description:
          "Matches multiple recorded catalogue attributes (not an exact product identification).",
      };
    case "similar_candidate":
      return {
        label: "Similar products",
        badgeVariant: "accent",
        description:
          "Shares several observable attributes with the item seen in this design.",
      };
    case "alternative_candidate":
      return {
        label: "Catalogue alternatives",
        badgeVariant: "neutral",
        description:
          "Same furniture category with partial attribute overlap.",
      };
    case "insufficient_evidence":
    default:
      return {
        label: "Catalogue alternatives · Limited evidence",
        badgeVariant: "warning",
        description:
          "Too few recorded catalogue attributes or offers to verify closeness.",
      };
  }
}

export function isWithinSelectedBudget(
  explanations: ReadonlyArray<MatchExplanation>,
): boolean {
  return explanations.some(
    (entry) => entry.factor === "budget" && entry.status === "matched",
  );
}

export function getRecognitionStatusLabel(
  status: RecognitionRunDisplayStatus,
): string {
  switch (status) {
    case "queued":
      return "Queued for analysis";
    case "processing":
      return "Analyzing design";
    case "completed":
      return "Analysis complete";
    case "partial":
      return "Partial analysis";
    case "failed":
      return "Analysis failed";
    case "cancelled":
      return "Analysis cancelled";
    case "unavailable":
      return "Recognition unavailable";
    case "not_started":
    default:
      return "Not analyzed yet";
  }
}

export function getExplanationStatusTone(
  status: MatchExplanation["status"],
): "success" | "warning" | "neutral" {
  switch (status) {
    case "matched":
      return "success";
    case "warning":
      return "warning";
    case "partial":
    case "missing":
    default:
      return "neutral";
  }
}
