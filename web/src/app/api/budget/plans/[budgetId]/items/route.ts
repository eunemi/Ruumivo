import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly budgetId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { budgetId } = await context.params;
  const badParam = validateUuidParams({ budgetId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/budget-plans/${budgetId}/items${qs ? `?${qs}` : ""}`,
    method: "GET",
    mutating: false,
  });
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { budgetId } = await context.params;
  const badParam = validateUuidParams({ budgetId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  let bodyText: string;
  try {
    bodyText = JSON.stringify((await request.json()) ?? {});
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/budget-plans/${budgetId}/items`,
    method: "POST",
    mutating: true,
    body: bodyText,
    contentType: "application/json",
  });
}
