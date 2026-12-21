import { NextResponse, type NextRequest } from "next/server";
import { isValidUuid } from "@/lib/designer/validation";

export const dynamic = "force-dynamic";

const NO_STORE = { "Cache-Control": "private, no-store", Pragma: "no-cache" };

export async function GET(
  request: NextRequest,
  context: { readonly params: Promise<{ readonly offerId: string }> },
) {
  const { offerId } = await context.params;
  if (!isValidUuid(offerId)) {
    return NextResponse.json(
      { error: { code: "INVALID_UUID", message: "Invalid offer ID." } },
      { status: 400, headers: NO_STORE },
    );
  }
  const baseUrl = process.env.RUUMIVO_API_BASE_URL?.trim().replace(/\/$/, "");
  if (!baseUrl) {
    return NextResponse.json(
      { error: { code: "UNCONFIGURED", message: "Price history backend is not configured." } },
      { status: 503, headers: NO_STORE },
    );
  }
  const qs = request.nextUrl.searchParams.toString();
  const target = `${baseUrl}/api/v1/catalogue/offers/${encodeURIComponent(offerId)}/price-history${qs ? `?${qs}` : ""}`;
  try {
    const res = await fetch(target, { method: "GET", cache: "no-store" });
    const text = await res.text();
    return new NextResponse(text, {
      status: res.status,
      headers: { ...NO_STORE, "Content-Type": res.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return NextResponse.json(
      { error: { code: "UPSTREAM_ERROR", message: "Unable to load offer price history." } },
      { status: 502, headers: NO_STORE },
    );
  }
}
