import type { NextRequest } from "next/server";
import { designerErrorResponse, forwardToFastApi } from "@/lib/designer/backend-proxy";
import { isValidUuid } from "@/lib/designer/validation";

export const dynamic = "force-dynamic";

interface RouteContext {
  readonly params: Promise<{ readonly categoryId: string }>;
}

export async function GET(request: NextRequest, context: RouteContext) {
  const { categoryId } = await context.params;
  if (!isValidUuid(categoryId)) {
    return designerErrorResponse(400, "INVALID_ID", "Invalid category identifier.");
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/categories/${categoryId}`,
    method: "GET",
    mutating: false,
  });
}

export async function PATCH(request: NextRequest, context: RouteContext) {
  const { categoryId } = await context.params;
  if (!isValidUuid(categoryId)) {
    return designerErrorResponse(400, "INVALID_ID", "Invalid category identifier.");
  }
  const body = await request.text();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/categories/${categoryId}`,
    method: "PATCH",
    mutating: true,
    body,
    contentType: "application/json",
  });
}

export async function DELETE(request: NextRequest, context: RouteContext) {
  const { categoryId } = await context.params;
  if (!isValidUuid(categoryId)) {
    return designerErrorResponse(400, "INVALID_ID", "Invalid category identifier.");
  }
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/categories/${categoryId}`,
    method: "DELETE",
    mutating: true,
  });
}
