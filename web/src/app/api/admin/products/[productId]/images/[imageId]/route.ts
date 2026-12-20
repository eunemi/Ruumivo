import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ productId: string; imageId: string }> },
) {
  const { productId, imageId } = await context.params;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images/${imageId}`,
    method: "GET",
    mutating: false,
  });
}

export async function PATCH(
  request: NextRequest,
  context: { params: Promise<{ productId: string; imageId: string }> },
) {
  const { productId, imageId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images/${imageId}`,
    method: "PATCH",
    mutating: true,
    body,
    contentType: "application/json",
  });
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ productId: string; imageId: string }> },
) {
  const { productId, imageId } = await context.params;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images/${imageId}`,
    method: "DELETE",
    mutating: true,
  });
}
