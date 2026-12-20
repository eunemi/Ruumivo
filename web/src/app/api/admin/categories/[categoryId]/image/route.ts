import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ categoryId: string }> },
) {
  const { categoryId } = await context.params;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/categories/${categoryId}/image`,
    method: "GET",
    mutating: false,
  });
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ categoryId: string }> },
) {
  const { categoryId } = await context.params;
  const body = await request.arrayBuffer();
  const contentType = request.headers.get("content-type") ?? undefined;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/categories/${categoryId}/image`,
    method: "POST",
    mutating: true,
    body,
    contentType,
    timeoutMs: 60_000,
  });
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ categoryId: string }> },
) {
  const { categoryId } = await context.params;
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/categories/${categoryId}/image`,
    method: "DELETE",
    mutating: true,
  });
}
