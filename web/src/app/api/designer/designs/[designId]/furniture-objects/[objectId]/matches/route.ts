import type { NextRequest } from "next/server";
import {
  designerErrorResponse,
  forwardToFastApi,
  validateUuidParams,
} from "@/lib/designer/backend-proxy";
import { isValidRecognizedObjectId } from "@/lib/designer/furniture-recognition";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{
    readonly designId: string;
    readonly objectId: string;
  }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { designId, objectId } = await context.params;
  const badParam = validateUuidParams({ designId });
  if (badParam) {
    return designerErrorResponse(422, "INVALID_UUID", `Invalid ${badParam}.`);
  }
  if (!isValidRecognizedObjectId(objectId)) {
    return designerErrorResponse(
      422,
      "INVALID_OBJECT_ID",
      "Invalid recognized object identifier.",
    );
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/designs/${designId}/furniture-objects/${encodeURIComponent(objectId)}/matches`,
    method: "GET",
    mutating: false,
  });
}
