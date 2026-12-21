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

export async function PATCH(request: NextRequest, context: RouteContext) {
  const { sessionId } = await context.params;
  const badParam = validateUuidParams({ sessionId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  let bodyText: string;
  try {
    const raw = (await request.json()) as unknown;
    bodyText = JSON.stringify(raw ?? {});
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/customization-sessions/${sessionId}/current-revision`,
    method: "PATCH",
    mutating: true,
    body: bodyText,
    contentType: "application/json",
  });
}
