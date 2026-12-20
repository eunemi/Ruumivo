import type { NextRequest } from "next/server";
import { designerErrorResponse, forwardToFastApi } from "@/lib/designer/backend-proxy";
import { isValidUuid } from "@/lib/designer/validation";

export const dynamic = "force-dynamic";

interface Ctx { readonly params: Promise<{ readonly productId: string }>; }

export async function PUT(request: NextRequest, ctx: Ctx) {
  const { productId } = await ctx.params;
  if (!isValidUuid(productId)) return designerErrorResponse(400, "INVALID_ID", "Invalid product ID.");
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/products/${productId}/classifications`, method: "PUT", mutating: true, body, contentType: "application/json" });
}
