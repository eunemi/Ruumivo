import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";
import { ROOM_IMAGE_MAX_BYTES } from "@/lib/designer/constants";

interface RouteContext {
  readonly params: Promise<{
    readonly projectId: string;
    readonly roomId: string;
  }>;
}

const MULTIPART_OVERHEAD_BYTES = 512 * 1024;

export async function GET(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/image`,
    method: "GET",
    mutating: false,
  });
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  const contentLengthHeader = request.headers.get("content-length");
  if (contentLengthHeader) {
    const declaredBytes = Number(contentLengthHeader);
    if (
      Number.isFinite(declaredBytes) &&
      declaredBytes > ROOM_IMAGE_MAX_BYTES + MULTIPART_OVERHEAD_BYTES
    ) {
      return designerErrorResponse(
        413,
        "image_too_large",
        "Room photographs must be 15 MiB or smaller.",
      );
    }
  }

  let incomingForm: FormData;
  try {
    incomingForm = await request.formData();
  } catch {
    return designerErrorResponse(
      400,
      "INVALID_MULTIPART",
      "Invalid multipart image upload payload.",
    );
  }

  const fileEntry = incomingForm.get("file");
  if (!(fileEntry instanceof File)) {
    return designerErrorResponse(
      400,
      "MISSING_FILE",
      "Select a JPEG, PNG, or WebP photograph to upload.",
    );
  }

  if (fileEntry.size <= 0) {
    return designerErrorResponse(
      422,
      "invalid_image_content",
      "The selected file is empty.",
    );
  }

  if (fileEntry.size > ROOM_IMAGE_MAX_BYTES) {
    return designerErrorResponse(
      413,
      "image_too_large",
      "Room photographs must be 15 MiB or smaller.",
    );
  }

  const outgoingForm = new FormData();
  outgoingForm.append("file", fileEntry, fileEntry.name || "room-photo");

  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/image`,
    method: "POST",
    mutating: true,
    body: outgoingForm,
    timeoutMs: 60000,
  });
}

export async function DELETE(request: NextRequest, context: RouteContext) {
  const { projectId, roomId } = await context.params;
  const badParam = validateUuidParams({ projectId, roomId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }

  return forwardToFastApi({
    request,
    apiPath: `/api/v1/projects/${projectId}/rooms/${roomId}/image`,
    method: "DELETE",
    mutating: true,
  });
}
