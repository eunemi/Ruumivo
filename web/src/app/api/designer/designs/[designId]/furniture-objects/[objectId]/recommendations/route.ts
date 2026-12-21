import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";
import { isValidRecognizedObjectId } from "@/lib/designer/furniture-recognition";
import { isValidRecommendationView } from "@/lib/designer/hotspots";

export const dynamic = "force-dynamic";

const ALLOWED_CURRENCIES = new Set(["INR", "USD", "EUR", "GBP"]);

interface RouteContext {
  readonly params: Promise<{
    readonly designId: string;
    readonly objectId: string;
  }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { designId, objectId } = await context.params;
  const badParam = validateUuidParams({ designId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  if (!isValidRecognizedObjectId(objectId)) {
    return designerErrorResponse(
      422,
      "INVALID_OBJECT_ID",
      "Invalid recognized object identifier.",
    );
  }

  const forwarded = new URLSearchParams();
  const currency = request.nextUrl.searchParams.get("currency");
  if (currency && ALLOWED_CURRENCIES.has(currency)) {
    forwarded.set("currency", currency);
  }
  const maxBudget = request.nextUrl.searchParams.get("max_budget");
  if (maxBudget && /^(?:0|[1-9]\d{0,9})(?:\.\d{1,2})?$/.test(maxBudget.trim())) {
    forwarded.set("max_budget", maxBudget.trim());
  }
  const view = request.nextUrl.searchParams.get("view");
  if (view && isValidRecommendationView(view)) {
    forwarded.set("view", view);
  }

  const qs = forwarded.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/designs/${designId}/furniture-objects/${encodeURIComponent(objectId)}/recommendations`,
    method: "GET",
    mutating: false,
    queryString: qs || undefined,
  });
}
