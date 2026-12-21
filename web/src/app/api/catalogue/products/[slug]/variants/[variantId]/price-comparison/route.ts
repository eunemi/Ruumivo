import { NextResponse, type NextRequest } from "next/server";
import { isValidPublicSlug } from "@/lib/catalogue/constants";
import { isValidUuid } from "@/lib/designer/validation";

export const dynamic = "force-dynamic";

const NO_STORE = { "Cache-Control": "private, no-store", Pragma: "no-cache" };

export async function GET(
  request: NextRequest,
  context: { readonly params: Promise<{ readonly slug: string; readonly variantId: string }> },
) {
  const { slug, variantId } = await context.params;
  if (!isValidPublicSlug(slug) || !isValidUuid(variantId)) {
    return NextResponse.json(
      { error: { code: "INVALID_PARAMS", message: "Invalid product slug or variant ID." } },
      { status: 400, headers: NO_STORE },
    );
  }
  const baseUrl = process.env.RUUMIVO_API_BASE_URL?.trim().replace(/\/$/, "");
  if (!baseUrl) {
    return NextResponse.json(
      { error: { code: "UNCONFIGURED", message: "Price comparison backend is not configured." } },
      { status: 503, headers: NO_STORE },
    );
  }
  const qs = request.nextUrl.searchParams.toString();
  const target = `${baseUrl}/api/v1/catalogue/products/${encodeURIComponent(slug)}/variants/${encodeURIComponent(variantId)}/price-comparison${qs ? `?${qs}` : ""}`;
  try {
    const res = await fetch(target, { method: "GET", cache: "no-store" });
    const text = await res.text();
    return new NextResponse(text, {
      status: res.status,
      headers: { ...NO_STORE, "Content-Type": res.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return NextResponse.json(
      { error: { code: "UPSTREAM_ERROR", message: "Unable to load retailer price comparison." } },
      { status: 502, headers: NO_STORE },
    );
  }
}
