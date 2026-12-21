import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function PUT(request: NextRequest, context: { params: Promise<{ importId: string }> }) {
  const { importId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/imports/${importId}/mapping`, method: "PUT", mutating: true, body, contentType: "application/json" });
}
