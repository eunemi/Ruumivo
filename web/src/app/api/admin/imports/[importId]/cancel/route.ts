import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function POST(request: NextRequest, context: { params: Promise<{ importId: string }> }) {
  const { importId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/imports/${importId}/cancel`, method: "POST", mutating: true });
}
