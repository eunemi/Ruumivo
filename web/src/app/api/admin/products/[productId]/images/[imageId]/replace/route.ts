import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ productId: string; imageId: string }> },
) {
  const { productId, imageId } = await context.params;
  const body = await request.arrayBuffer();
  const contentType = request.headers.get("content-type") ?? undefined;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images/${imageId}/replace`,
    method: "POST",
    mutating: true,
    body,
    contentType,
    timeoutMs: 60_000,
  });
}
