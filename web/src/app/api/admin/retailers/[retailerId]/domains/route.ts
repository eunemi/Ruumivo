import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";
export const dynamic = "force-dynamic";
export async function GET(request: NextRequest, context: { params: Promise<{ retailerId: string }> }) {
  const { retailerId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}/domains`, method: "GET", mutating: false });
}
export async function POST(request: NextRequest, context: { params: Promise<{ retailerId: string }> }) {
  const { retailerId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/retailers/${retailerId}/domains`, method: "POST", mutating: true, body, contentType: "application/json" });
}
