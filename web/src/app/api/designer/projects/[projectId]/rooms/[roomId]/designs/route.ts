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

export async function GET(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  const filtered = new URLSearchParams();
  const page = request.nextUrl.searchParams.get("page");
  const limit = request.nextUrl.searchParams.get("limit");
  if (page) filtered.set("page", page);
  if (limit) filtered.set("limit", limit);

  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/designs`,
    method: "GET",
    mutating: false,
    queryString: filtered.toString() || undefined,
  });
}
