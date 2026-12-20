import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function GET(request: NextRequest, context: { params: Promise<{ brandId: string }> }) {
  const { brandId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/brands/${brandId}/products`, method: "GET", mutating: false });
}
