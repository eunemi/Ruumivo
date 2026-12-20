import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest, context: { params: Promise<{ offerId: string }> }) {
  const { offerId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/offers/${offerId}`, method: "GET", mutating: false });
}

export async function PATCH(request: NextRequest, context: { params: Promise<{ offerId: string }> }) {
  const { offerId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/offers/${offerId}`, method: "PATCH", mutating: true, body, contentType: "application/json" });
}
