import { revalidatePath } from "next/cache";
import { NextResponse, type NextRequest } from "next/server";
import type { User } from "@supabase/auth-js";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { getAuthOrigin } from "@/lib/supabase/redirects";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import {
  AVATAR_BUCKET,
  AVATAR_MAX_BYTES,
  AVATAR_SIGNED_URL_TTL_SECONDS,
  inspectAvatarImageBuffer,
} from "@/lib/validation/avatar-image";
import { validateOwnedAvatarPath } from "@/lib/validation/profile";

function jsonNoStore(
  body: Record<string, unknown>,
  status: number,
): NextResponse {
  const response = NextResponse.json(body, { status });
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

/**
 * Enforces same-origin requests via Fetch Metadata (`Sec-Fetch-Site`) and `Origin`/`Referer` comparison
 * to mitigate cross-site request forgery on mutating avatar operations.
 */
function isTrustedSameOriginRequest(request: NextRequest): boolean {
  const secFetchSite = request.headers.get("sec-fetch-site");
  if (
    secFetchSite &&
    secFetchSite !== "same-origin" &&
    secFetchSite !== "same-site" &&
    secFetchSite !== "none"
  ) {
    return false;
  }

  const expectedOrigins = new Set<string>([request.nextUrl.origin]);
  const configuredOrigin = getAuthOrigin(request.headers);
  if (configuredOrigin) {
    expectedOrigins.add(configuredOrigin);
  }

  const originHeader = request.headers.get("origin");
  if (originHeader) {
    return expectedOrigins.has(originHeader);
  }

  const refererHeader = request.headers.get("referer");
  if (refererHeader) {
    try {
      const refererOrigin = new URL(refererHeader).origin;
      return expectedOrigins.has(refererOrigin);
    } catch {
      return false;
    }
  }

  return false;
}

type AuthorizedContextResult =
  | {
      readonly ok: true;
      readonly supabase: Awaited<ReturnType<typeof createSupabaseServerClient>>;
      readonly user: User;
    }
  | {
      readonly ok: false;
      readonly response: NextResponse;
    };

async function requireAuthorizedAvatarContext(
  request: NextRequest,
): Promise<AuthorizedContextResult> {
  if (!isTrustedSameOriginRequest(request)) {
    return {
      ok: false,
      response: jsonNoStore({ error: "Forbidden request origin." }, 403),
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      ok: false,
      response: jsonNoStore(
        { error: "Avatar storage requires a configured Supabase project." },
        503,
      ),
    };
  }

  const supabase = await createSupabaseServerClient();
  const {
    data: { user },
    error: userError,
  } = await supabase.auth.getUser();

  if (userError || !user) {
    return {
      ok: false,
      response: jsonNoStore({ error: "Authentication is required." }, 401),
    };
  }

  return { ok: true, supabase, user };
}

async function readOwnedAvatarPath(
  supabase: Awaited<ReturnType<typeof createSupabaseServerClient>>,
  userId: string,
): Promise<{ readonly path: string | null; readonly failed: boolean }> {
  const { data: currentProfile, error } = await supabase
    .from("profiles")
    .select("avatar_path")
    .eq("id", userId)
    .maybeSingle();

  if (error) {
    return { path: null, failed: true };
  }

  const ownedPath = validateOwnedAvatarPath(currentProfile?.avatar_path, userId)
    ? currentProfile?.avatar_path
    : null;

  return { path: ownedPath ?? null, failed: false };
}

async function tryRemoveAvatarObject(
  supabase: Awaited<ReturnType<typeof createSupabaseServerClient>>,
  objectPath: string,
): Promise<void> {
  try {
    await supabase.storage.from(AVATAR_BUCKET).remove([objectPath]);
  } catch {
    // Cleanup failures should not roll back a committed profile update.
  }
}

/**
 * Handles validated private avatar upload and safe replacement in Supabase Storage (`avatars`).
 */
export async function POST(request: NextRequest): Promise<NextResponse> {
  const authResult = await requireAuthorizedAvatarContext(request);
  if (!authResult.ok) {
    return authResult.response;
  }

  const { supabase, user } = authResult;

  const contentLengthHeader = request.headers.get("content-length");
  if (contentLengthHeader) {
    const declaredBytes = Number(contentLengthHeader);
    if (
      Number.isFinite(declaredBytes) &&
      declaredBytes > AVATAR_MAX_BYTES + 256 * 1024
    ) {
      return jsonNoStore(
        { error: "Avatar images must be 5 MB or smaller." },
        413,
      );
    }
  }

  let formData: FormData;
  try {
    formData = await request.formData();
  } catch {
    return jsonNoStore({ error: "Invalid multipart upload payload." }, 400);
  }

  const uploadedEntry = formData.get("avatar");
  if (!(uploadedEntry instanceof File)) {
    return jsonNoStore(
      { error: "Select a JPEG, PNG, or WebP image file to upload." },
      400,
    );
  }

  if (uploadedEntry.size === 0) {
    return jsonNoStore(
      { error: "The selected file is empty. Please choose a valid image." },
      400,
    );
  }

  if (uploadedEntry.size > AVATAR_MAX_BYTES) {
    return jsonNoStore(
      { error: "Avatar images must be 5 MB or smaller." },
      413,
    );
  }

  const buffer = await uploadedEntry.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  const inspection = inspectAvatarImageBuffer(bytes, uploadedEntry.type);

  if (!inspection.valid) {
    return jsonNoStore({ error: inspection.error }, 400);
  }

  const currentAvatar = await readOwnedAvatarPath(supabase, user.id);
  if (currentAvatar.failed) {
    return jsonNoStore(
      { error: "Could not verify your profile before uploading." },
      500,
    );
  }

  const newAvatarPath = `${user.id}/${crypto.randomUUID()}.${inspection.extension}`;

  const { error: uploadError } = await supabase.storage
    .from(AVATAR_BUCKET)
    .upload(newAvatarPath, Buffer.from(bytes), {
      contentType: inspection.mimeType,
      cacheControl: "300",
      upsert: false,
    });

  if (uploadError) {
    return jsonNoStore(
      {
        error:
          "Unable to store your avatar image right now. Verify avatar storage setup and try again.",
      },
      500,
    );
  }

  const { error: dbUpdateError } = await supabase
    .from("profiles")
    .update({ avatar_path: newAvatarPath })
    .eq("id", user.id)
    .select("avatar_path")
    .single();

  if (dbUpdateError) {
    await tryRemoveAvatarObject(supabase, newAvatarPath);
    return jsonNoStore(
      {
        error: "Unable to link your new avatar to your profile right now.",
      },
      500,
    );
  }

  if (currentAvatar.path && currentAvatar.path !== newAvatarPath) {
    await tryRemoveAvatarObject(supabase, currentAvatar.path);
  }

  const { data: signedData } = await supabase.storage
    .from(AVATAR_BUCKET)
    .createSignedUrl(newAvatarPath, AVATAR_SIGNED_URL_TTL_SECONDS);

  revalidatePath("/", "layout");

  return jsonNoStore(
    {
      ok: true,
      avatarPath: newAvatarPath,
      avatarUrl: signedData?.signedUrl ?? null,
      message: "Your profile photo has been updated.",
    },
    200,
  );
}

/**
 * Removes the authenticated user's persisted avatar reference and cleans up the owned storage object.
 */
export async function DELETE(request: NextRequest): Promise<NextResponse> {
  const authResult = await requireAuthorizedAvatarContext(request);
  if (!authResult.ok) {
    return authResult.response;
  }

  const { supabase, user } = authResult;
  const currentAvatar = await readOwnedAvatarPath(supabase, user.id);

  if (currentAvatar.failed) {
    return jsonNoStore(
      { error: "Could not read your current profile photo state." },
      500,
    );
  }

  const { error: dbClearError } = await supabase
    .from("profiles")
    .update({ avatar_path: null })
    .eq("id", user.id)
    .select("id")
    .single();

  if (dbClearError) {
    return jsonNoStore(
      { error: "Unable to remove your profile photo right now." },
      500,
    );
  }

  if (currentAvatar.path) {
    await tryRemoveAvatarObject(supabase, currentAvatar.path);
  }

  revalidatePath("/", "layout");

  return jsonNoStore(
    {
      ok: true,
      message: "Your profile photo has been removed.",
    },
    200,
  );
}
