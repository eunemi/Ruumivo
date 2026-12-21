import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly sessionId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { sessionId } = await context.params;
  const badParam = validateUuidParams({ sessionId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/customization-sessions/${sessionId}/revision-tree${qs ? `?${qs}` : ""}`,
    method: "GET",
    mutating: false,
  });
}
