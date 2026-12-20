import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest, context: { params: Promise<{ attributeId: string }> }) {
  const { attributeId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/attributes/${attributeId}`, method: "GET", mutating: false });
}

export async function PATCH(request: NextRequest, context: { params: Promise<{ attributeId: string }> }) {
  const { attributeId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/attributes/${attributeId}`, method: "PATCH", mutating: true, body, contentType: "application/json" });
}
