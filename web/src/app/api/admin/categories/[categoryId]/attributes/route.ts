import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest, context: { params: Promise<{ categoryId: string }> }) {
  const { categoryId } = await context.params;
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/categories/${categoryId}/attributes`, method: "GET", mutating: false });
}

export async function PUT(request: NextRequest, context: { params: Promise<{ categoryId: string }> }) {
  const { categoryId } = await context.params;
  const body = await request.text();
  return forwardToFastApi({ request, apiPath: `/api/v1/admin/categories/${categoryId}/attributes`, method: "PUT", mutating: true, body, contentType: "application/json" });
}
