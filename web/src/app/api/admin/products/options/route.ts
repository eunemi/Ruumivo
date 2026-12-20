import type { NextRequest } from "next/server";
import { forwardToFastApi } from "@/lib/designer/backend-proxy";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  return forwardToFastApi({
    request,
    apiPath: "/api/v1/admin/products/options",
    method: "GET",
    mutating: false,
  });
}
