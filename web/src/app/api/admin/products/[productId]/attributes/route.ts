import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest, context: { params: Promise<{ productId: string }> }) {
  const { productId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}/attributes`, method: "GET", mutating: false });
}

export async function PUT(request: NextRequest, context: { params: Promise<{ productId: string }> }) {
  const { productId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}/attributes`, method: "PUT", mutating: true, body, contentType: "application/json" });
}
