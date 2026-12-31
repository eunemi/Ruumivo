import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

interface RouteContext {
  readonly params: Promise<{
    readonly projectId: string;
    readonly roomId: string;
  }>;
}

/**
 * Authenticated read-only proxy for GET /api/v1/projects/{projectId}/rooms/{roomId}/workspace-summary.
 */
export async function GET(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/workspace-summary`,
    method: "GET",
    mutating: false,
  });
}
