import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/categories${qs ? `?${qs}` : ""}`,
    method: "GET",
    mutating: false,
  });
}

export async function POST(request: NextRequest) {
  const body = await request.text();
  return forwardToFastApi({
    request,
    apiPath: "/api/v1/admin/categories",
    method: "POST",
    mutating: true,
    body,
    contentType: "application/json",
  });
}
