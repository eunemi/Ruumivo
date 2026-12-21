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
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/budget-plans/${budgetId}/summary`,
    method: "GET",
    mutating: false,
  });
}
