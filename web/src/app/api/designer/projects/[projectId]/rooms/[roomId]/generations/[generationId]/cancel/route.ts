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
    readonly generationId: string;
  }>;
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { projectId, roomId, generationId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId, generationId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/generations/${generationId}/cancel`,
    method: "POST",
    mutating: true,
  });
}
