import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly designId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { designId } = await context.params;
  const badParam = validateUuidParams({ designId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/designs/${designId}/furniture-objects`,
    method: "GET",
    mutating: false,
  });
}
