import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";
import { ROOM_TYPE_OPTIONS } from "@/lib/designer/constants";

const VALID_ROOM_TYPES = new Set<string>(
  ROOM_TYPE_OPTIONS.map((option) => option.value),
);

interface RouteContext {
  readonly params: Promise<{
    readonly projectId: string;
    readonly roomId: string;
  }>;
}

/**
 * Updates supported room metadata (`room_type`) via FastAPI PATCH /rooms/{room_id}.
 */
export async function PATCH(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }

  if (
    !body ||
    typeof body !== "object" ||
    typeof (body as Record<string, unknown>).room_type !== "string" ||
    !VALID_ROOM_TYPES.has((body as Record<string, string>).room_type ?? "")
  ) {
    return designerErrorResponse(
      422,
      "invalid_room_type",
      "Select a supported room type.",
    );
  }

  const roomType = (body as { readonly room_type: string }).room_type;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}`,
    method: "PATCH",
    mutating: true,
    contentType: "application/json",
    body: JSON.stringify({ room_type: roomType }),
  });
}
