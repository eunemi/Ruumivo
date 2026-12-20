import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function GET(request: NextRequest, context: { params: Promise<{ retailerId: string }> }) {
  const { retailerId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}`, method: "GET", mutating: false });
}
export async function PATCH(request: NextRequest, context: { params: Promise<{ retailerId: string }> }) {
  const { retailerId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}`, method: "PATCH", mutating: true, body, contentType: "application/json" });
}
export async function DELETE(request: NextRequest, context: { params: Promise<{ retailerId: string }> }) {
  const { retailerId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}`, method: "DELETE", mutating: true });
}
