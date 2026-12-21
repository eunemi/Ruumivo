import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly projectId: string; readonly roomId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/budget-plans`,
    method: "GET",
    mutating: false,
  });
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  let bodyText: string;
  try {
    bodyText = JSON.stringify((await request.json()) ?? {});
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/budget-plans`,
    method: "POST",
    mutating: true,
    body: bodyText,
    contentType: "application/json",
  });
}
