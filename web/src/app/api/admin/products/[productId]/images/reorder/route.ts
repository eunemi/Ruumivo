import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ productId: string }> },
) {
  const { productId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images/reorder`,
    method: "POST",
    mutating: true,
    body,
    contentType: "application/json",
  });
}
