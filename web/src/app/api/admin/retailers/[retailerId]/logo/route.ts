import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function POST(request: NextRequest, context: { params: Promise<{ retailerId: string }> }) {
  const { retailerId } = await context.params;
  const body = await request.arrayBuffer();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}/logo`, method: "POST", mutating: true, body, contentType: request.headers.get("content-type") ?? undefined, timeoutMs: 60_000 });
}
export async function DELETE(request: NextRequest, context: { params: Promise<{ retailerId: string }> }) {
  const { retailerId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}/logo`, method: "DELETE", mutating: true });
}
