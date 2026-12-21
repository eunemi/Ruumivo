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

export async function PATCH(request: NextRequest, context: RouteContext) {
  const { budgetId, itemId } = await context.params;
  const badParam = validateUuidParams({ budgetId, itemId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  let bodyText: string;
  try {
    bodyText = JSON.stringify((await request.json()) ?? {});
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/budget-plans/${budgetId}/items/${itemId}`,
    method: "PATCH",
    mutating: true,
    body: bodyText,
    contentType: "application/json",
  });
}

export async function DELETE(request: NextRequest, context: RouteContext) {
  const { budgetId, itemId } = await context.params;
  const badParam = validateUuidParams({ budgetId, itemId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/budget-plans/${budgetId}/items/${itemId}${qs ? `?${qs}` : ""}`,
    method: "DELETE",
    mutating: true,
  });
}
