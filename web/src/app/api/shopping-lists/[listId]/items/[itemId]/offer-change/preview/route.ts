import type { NextRequest } from "next/server";
import { designerErrorResponse, forwardToFastApi, validateUuidParams } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly listId: string; readonly itemId: string }>;
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { listId, itemId } = await context.params;
  const bad = validateUuidParams({ listId, itemId });
  if (bad) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${bad}.`);
  let body: string;
  try { body = JSON.stringify((await request.json()) ?? {}); } catch { return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload."); }
  return forwardToFastApi({ request, apiPath: `/api/v1/shopping-lists/${listId}/items/${itemId}/offer-change/preview`, method: "POST", mutating: true, body, contentType: "application/json" });
}
