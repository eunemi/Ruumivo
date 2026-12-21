import { NextResponse, type NextRequest } from "next/server";
import { parseSearchQuery } from "@/lib/catalogue/search";
import { fetchPublicSearch } from "@/lib/catalogue/server-api";

const NO_STORE_HEADERS = {
  "Cache-Control": "private, no-store",
  Pragma: "no-cache",
};

export async function GET(request: NextRequest) {
  const raw: Record<string, string | string[] | undefined> = {};
  for (const key of new Set(request.nextUrl.searchParams.keys())) {
    const vals = request.nextUrl.searchParams.getAll(key);
    raw[key] = vals.length > 1 ? vals : vals[0];
  }
  const parsed = parseSearchQuery(raw);
  const result = await fetchPublicSearch(parsed);
  if (!result.ok) {
    const status =
      result.status === "unconfigured" ? 503 : result.status === "not_found" ? 404 : 502;
    return NextResponse.json(
      { error: { code: result.status.toUpperCase(), message: result.message } },
      { status, headers: NO_STORE_HEADERS },
    );
  }
  return NextResponse.json(result.data, { status: 200, headers: NO_STORE_HEADERS });
}
