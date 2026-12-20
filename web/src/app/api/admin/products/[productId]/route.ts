import type { NextRequest } from "next/server";
import { designerErrorResponse, forwardToFastApi } from "@/lib/designer/backend-proxy";
import { isValidUuid } from "@/lib/designer/validation";

export const dynamic = "force-dynamic";

interface Ctx { readonly params: Promise<{ readonly productId: string }>; }

export async function GET(request: NextRequest, ctx: Ctx) {
  const { productId } = await ctx.params;
  if (!isValidUuid(productId)) return designerErrorResponse(400, "INVALID_ID", "Invalid product ID.");
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}`, method: "GET", mutating: false });
}

export async function PATCH(request: NextRequest, ctx: Ctx) {
  const { productId } = await ctx.params;
  if (!isValidUuid(productId)) return designerErrorResponse(400, "INVALID_ID", "Invalid product ID.");
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}`, method: "PATCH", mutating: true, body, contentType: "application/json" });
}

export async function DELETE(request: NextRequest, ctx: Ctx) {
  const { productId } = await ctx.params;
  if (!isValidUuid(productId)) return designerErrorResponse(400, "INVALID_ID", "Invalid product ID.");
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}`, method: "DELETE", mutating: true });
}
