import { NextResponse, type NextRequest } from "next/server";
import { getTrustedApiBaseUrl } from "@/lib/designer/backend-proxy";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { isSupabaseConfigured } from "@/lib/supabase/env";

export const dynamic = "force-dynamic";

const NO_STORE = { "Cache-Control": "private, no-store", Pragma: "no-cache" };

export async function GET(
  request: NextRequest,
  context: { readonly params: Promise<{ readonly templateType: string }> },
) {
  const { templateType } = await context.params;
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

  const fmt = request.nextUrl.searchParams.get("format") === "xlsx" ? "xlsx" : "csv";
  const upstream = await fetch(
    `${apiBase}/api/v1/admin/imports/templates/${encodeURIComponent(templateType)}?format=${fmt}`,
    {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    },
  );
  if (!upstream.ok) {
    return NextResponse.json(
      { error: { code: `HTTP_${upstream.status}`, message: "Unable to download template." } },
      { status: upstream.status, headers: NO_STORE },
    );
  }
  const bytes = await upstream.arrayBuffer();
  return new NextResponse(bytes, {
    status: 200,
    headers: {
      ...NO_STORE,
      "Content-Type": upstream.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition":
        upstream.headers.get("content-disposition") ??
        `attachment; filename="ruumivo-${templateType}-template.${fmt}"`,
    },
  });
}
