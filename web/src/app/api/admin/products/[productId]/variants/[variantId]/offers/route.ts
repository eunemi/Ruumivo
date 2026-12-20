import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest, context: { params: Promise<{ productId: string; variantId: string }> }) {
  const { productId, variantId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}/variants/${variantId}/offers`, method: "GET", mutating: false });
}

export async function POST(request: NextRequest, context: { params: Promise<{ productId: string; variantId: string }> }) {
  const { productId, variantId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}/variants/${variantId}/offers`, method: "POST", mutating: true, body, contentType: "application/json" });
}
