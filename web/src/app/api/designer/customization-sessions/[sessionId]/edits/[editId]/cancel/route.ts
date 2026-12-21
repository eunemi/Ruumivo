import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{
    readonly sessionId: string;
    readonly editId: string;
  }>;
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { sessionId, editId } = await context.params;
  const badParam = validateUuidParams({ sessionId, editId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/customization-sessions/${sessionId}/edits/${editId}/cancel`,
    method: "POST",
    mutating: true,
  });
}
