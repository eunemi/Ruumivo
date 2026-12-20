import { NextResponse, type NextRequest } from "next/server";
import { isValidPublicSlug } from "@/lib/catalogue/constants";
import { fetchPublicProductSummary } from "@/lib/catalogue/server-api";

const NO_STORE_HEADERS = {
  "Cache-Control": "private, no-store",
  Pragma: "no-cache",
};

export async function GET(
  _request: NextRequest,
  context: { readonly params: Promise<{ readonly slug: string }> },
) {
  const { slug } = await context.params;
  if (!isValidPublicSlug(slug)) {
    return NextResponse.json(
      { error: { code: "INVALID_PRODUCT_SLUG", message: "Invalid product identifier." } },
      { status: 400, headers: NO_STORE_HEADERS },
    );
  }

  const result = await fetchPublicProductSummary(slug);
  if (!result.ok) {
    const status =
      result.status === "not_found" ? 404 : result.status === "unconfigured" ? 503 : 502;
    return NextResponse.json(
      { error: { code: result.status.toUpperCase(), message: result.message } },
      { status, headers: NO_STORE_HEADERS },
    );
  }

  return NextResponse.json(result.data, { status: 200, headers: NO_STORE_HEADERS });
}
