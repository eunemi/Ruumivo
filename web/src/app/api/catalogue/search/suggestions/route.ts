import { NextResponse, type NextRequest } from "next/server";
import { fetchPublicSuggestions } from "@/lib/catalogue/server-api";

const NO_STORE_HEADERS = {
  "Cache-Control": "private, no-store",
  Pragma: "no-cache",
};

export async function GET(request: NextRequest) {
  const rawQ = request.nextUrl.searchParams.get("q") ?? "";
  if (rawQ.length > 120) {
    return NextResponse.json(
      { error: { code: "SEARCH_QUERY_TOO_LONG", message: "Query exceeds 120 characters." } },
      { status: 400, headers: NO_STORE_HEADERS },
    );
  }
  const result = await fetchPublicSuggestions(rawQ);
  if (!result.ok) {
    const status = result.status === "unconfigured" ? 503 : 502;
    return NextResponse.json(
      { error: { code: result.status.toUpperCase(), message: result.message } },
      { status, headers: NO_STORE_HEADERS },
    );
  }
  return NextResponse.json(result.data, { status: 200, headers: NO_STORE_HEADERS });
}
