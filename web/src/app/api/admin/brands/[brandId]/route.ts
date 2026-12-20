import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function GET(request: NextRequest, context: { params: Promise<{ brandId: string }> }) {
  const { brandId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/brands/${brandId}`, method: "GET", mutating: false });
}
export async function PATCH(request: NextRequest, context: { params: Promise<{ brandId: string }> }) {
  const { brandId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/brands/${brandId}`, method: "PATCH", mutating: true, body, contentType: "application/json" });
}
export async function DELETE(request: NextRequest, context: { params: Promise<{ brandId: string }> }) {
  const { brandId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/brands/${brandId}`, method: "DELETE", mutating: true });
}
