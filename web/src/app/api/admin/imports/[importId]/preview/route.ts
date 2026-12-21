import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function GET(request: NextRequest, context: { params: Promise<{ importId: string }> }) {
  const { importId } = await context.params;
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/imports/${importId}/preview${qs ? `?${qs}` : ""}`, method: "GET", mutating: false });
}
