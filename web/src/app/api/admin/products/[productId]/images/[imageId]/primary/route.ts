import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ productId: string; imageId: string }> },
) {
  const { productId, imageId } = await context.params;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images/${imageId}/primary`,
    method: "POST",
    mutating: true,
  });
}
