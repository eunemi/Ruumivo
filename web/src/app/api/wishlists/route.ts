import type { NextRequest } from "next/server";
import { designerErrorResponse, forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  return forwardToFastApi({
    request,
    apiPath: "/api/v1/wishlists",
    method: "GET",
    mutating: false,
  });
}

export async function POST(request: NextRequest) {
  let bodyText: string;
  try {
    bodyText = JSON.stringify((await request.json()) ?? {});
  } catch {
    return designerErrorResponse(400, "INVALID_JSON", "Invalid JSON payload.");
  }
  return forwardToFastApi({
    request,
    apiPath: "/api/v1/wishlists",
    method: "POST",
    mutating: true,
    body: bodyText,
    contentType: "application/json",
  });
}
