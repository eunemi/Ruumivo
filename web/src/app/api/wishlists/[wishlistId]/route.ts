import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly wishlistId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { wishlistId } = await context.params;
  const badParam = validateUuidParams({ wishlistId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/wishlists/${wishlistId}`,
    method: "GET",
    mutating: false,
  });
}

export async function PATCH(request: NextRequest, context: RouteContext) {
  const { wishlistId } = await context.params;
  const badParam = validateUuidParams({ wishlistId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  let bodyText: string;
  try {
    bodyText = JSON.stringify((await request.json()) ?? {});
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/wishlists/${wishlistId}`,
    method: "PATCH",
    mutating: true,
    body: bodyText,
    contentType: "application/json",
  });
}

export async function DELETE(request: NextRequest, context: RouteContext) {
  const { wishlistId } = await context.params;
  const badParam = validateUuidParams({ wishlistId });
  if (badParam) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/wishlists/${wishlistId}`,
    method: "DELETE",
    mutating: true,
  });
}
