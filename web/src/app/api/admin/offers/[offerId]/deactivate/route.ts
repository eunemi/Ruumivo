import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest, context: { params: Promise<{ offerId: string }> }) {
  const { offerId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/offers/${offerId}/deactivate`, method: "POST", mutating: true, body, contentType: "application/json" });
}
