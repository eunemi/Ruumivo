import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ productId: string }> },
) {
  const { productId } = await context.params;
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images${qs ? `?${qs}` : ""}`,
    method: "GET",
    mutating: false,
  });
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ productId: string }> },
) {
  const { productId } = await context.params;
  const body = await request.arrayBuffer();
  const contentType = request.headers.get("content-type") ?? undefined;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/products/${productId}/images`,
    method: "POST",
    mutating: true,
    body,
    contentType,
    timeoutMs: 60_000,
  });
}
