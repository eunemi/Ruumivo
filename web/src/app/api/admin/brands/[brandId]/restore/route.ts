import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function POST(request: NextRequest, context: { params: Promise<{ brandId: string }> }) {
  const { brandId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/brands/${brandId}/restore`, method: "POST", mutating: true, body, contentType: "application/json" });
}
