import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly designId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { designId } = await context.params;
  const badParam = validateUuidParams({ designId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/designs/${designId}/furniture-recognition`,
    method: "GET",
    mutating: false,
  });
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { designId } = await context.params;
  const badParam = validateUuidParams({ designId });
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
    apiPath: `/api/v1/designs/${designId}/furniture-recognition`,
    method: "POST",
    mutating: true,
    body: bodyText,
    contentType: "application/json",
  });
}
