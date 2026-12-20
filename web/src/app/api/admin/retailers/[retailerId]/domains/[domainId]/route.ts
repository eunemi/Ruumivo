import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function PATCH(request: NextRequest, context: { params: Promise<{ retailerId: string; domainId: string }> }) {
  const { retailerId, domainId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}/domains/${domainId}`, method: "PATCH", mutating: true, body, contentType: "application/json" });
}
