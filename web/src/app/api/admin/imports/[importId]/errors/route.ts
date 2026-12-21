import { NextResponse, type NextRequest } from "next/server";
import { forwardToFastApi, getTrustedApiBaseUrl } from "@/lib/designer/backend-proxy";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

const NO_STORE = { "Cache-Control": "private, no-store", Pragma: "no-cache" };

export async function GET(
  request: NextRequest,
  context: { readonly params: Promise<{ readonly importId: string }> },
) {
  const { importId } = await context.params;
  if (request.nextUrl.searchParams.get("format") === "csv") {
    const apiBase = getTrustedApiBaseUrl();
    if (!apiBase || !isSupabaseConfigured()) {
      return NextResponse.json(
        { error: { code: "BACKEND_UNCONFIGURED", message: "Backend is not configured." } },
        { status: 503, headers: NO_STORE },
      );
    }
    const supabase = await createSupabaseServerClient();
    const { data: sessionData } = await supabase.auth.getSession();
    const token = sessionData.session?.access_token;
    if (!token) {
      return NextResponse.json(
        { error: { code: "UNAUTHENTICATED", message: "Authentication required." } },
        { status: 401, headers: NO_STORE },
      );
    }
    const upstream = await fetch(
      `${apiBase}/api/v1/admin/imports/${encodeURIComponent(importId)}/errors?format=csv`,
      {
        method: "GET",
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      },
    );
    if (!upstream.ok) {
      return NextResponse.json(
        { error: { code: `HTTP_${upstream.status}`, message: "Unable to download error report." } },
        { status: upstream.status, headers: NO_STORE },
      );
    }
    const bytes = await upstream.arrayBuffer();
    return new NextResponse(bytes, {
      status: 200,
      headers: {
        ...NO_STORE,
        "Content-Type": "text/csv; charset=utf-8",
        "Content-Disposition":
          upstream.headers.get("content-disposition") ??
          `attachment; filename="ruumivo-import-errors-${importId}.csv"`,
      },
    });
  }

  const qs = request.nextUrl.searchParams.toString();
  return forwardToFastApi({
    request,
    apiPath: `/api/v1/admin/imports/${importId}/errors${qs ? `?${qs}` : ""}`,
    method: "GET",
    mutating: false,
  });
}
