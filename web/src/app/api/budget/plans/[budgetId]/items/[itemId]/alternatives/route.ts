import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly budgetId: string; readonly itemId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { budgetId, itemId } = await context.params;
  const badParam = validateUuidParams({ budgetId, itemId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/budget-plans/${budgetId}/items/${itemId}/alternatives${qs ? `?${qs}` : ""}`,
    method: "GET",
    mutating: false,
  });
}
