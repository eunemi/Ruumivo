import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function POST(request: NextRequest) {
  const body = await request.text();
  return forwardToFastApi({
    request,
    apiPath: "/api/v1/admin/categories/reorder",
    method: "POST",
    mutating: true,
    body,
    contentType: "application/json",
  });
}
