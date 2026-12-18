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

const ALLOWED_LIST_PARAMS = new Set(["page", "limit", "status", "sort_order"]);

export async function GET(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  const filtered = new URLSearchParams();
  request.nextUrl.searchParams.forEach((value, key) => {
    if (ALLOWED_LIST_PARAMS.has(key)) {
      filtered.set(key, value);
    }
  });

  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/generations`,
    method: "GET",
    mutating: false,
    queryString: filtered.toString() || undefined,
  });
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  const idempotencyKey = request.headers.get("idempotency-key")?.trim() ?? "";
  if (
    idempotencyKey.length < 4 ||
    idempotencyKey.length > 128 ||
    /[\r\n\u0000]/.test(idempotencyKey)
  ) {
    return designerErrorResponse(
      422,
      "DESIGN_PREFERENCE_CONFLICT",
      "A valid Idempotency-Key header is required.",
    );
  }

  let bodyText: string;
  try {
    bodyText = await request.text();
    if (!bodyText || bodyText.length > 32 * 1024) {
      return designerErrorResponse(
        400,
        "INVALID_PAYLOAD",
        "Request payload is missing or exceeds allowed size.",
      );
    }
    const parsed = JSON.parse(bodyText);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return designerErrorResponse(
        400,
        "INVALID_JSON",
        "Request body must be a JSON object.",
      );
    }
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }

  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/generations`,
    method: "POST",
    mutating: true,
    contentType: "application/json",
    idempotencyKey,
    body: bodyText,
  });
}
