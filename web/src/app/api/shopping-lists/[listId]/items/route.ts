import type { NextRequest } from "next/server";
import { designerErrorResponse, forwardToFastApi, validateUuidParams } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly listId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { listId } = await context.params;
  const bad = validateUuidParams({ listId });
  if (bad) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${bad}.`);
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({ request, apiPath: `/api/v1/shopping-lists/${listId}/items${qs ? `?${qs}` : ""}`, method: "GET", mutating: false });
}

export async function POST(request: NextRequest, context: RouteContext) {
  const { listId } = await context.params;
  const bad = validateUuidParams({ listId });
  if (bad) return designerErrorResponse(422, "INVALID_UUID", `Invalid ${bad}.`);
  let body: string;
  try { body = JSON.stringify((await request.json()) ?? {}); } catch { return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload."); }
  return forwardToFastApi({ request, apiPath: `/api/v1/shopping-lists/${listId}/items`, method: "POST", mutating: true, body, contentType: "application/json" });
}
