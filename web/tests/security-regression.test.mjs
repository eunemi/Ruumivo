import assert from "node:assert/strict";
import Module from "node:module";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const TESTS_DIR = path.dirname(fileURLToPath(import.meta.url));
const BUILD_DIR = path.resolve(TESTS_DIR, "../coverage/test-build");

const originalResolve = Module._resolveFilename;
Module._resolveFilename = function resolveAlias(request, parent, isMain, options) {
  if (typeof request === "string" && request.startsWith("@/")) {
    return originalResolve.call(
      this,
      path.join(BUILD_DIR, request.slice(2)),
      parent,
      isMain,
      options,
    );
  }
  return originalResolve.call(this, request, parent, isMain, options);
};

const {
  AUTH_LIFECYCLE_ROUTES,
  DEFAULT_AUTHENTICATED_ROUTE,
  GUEST_ONLY_ROUTES,
  PROTECTED_API_ROUTES,
  PROTECTED_ROUTES,
  isAuthNoStoreRoute,
  isGuestOnlyRoute,
  isProtectedApiRoute,
  isProtectedRoute,
  isSupportedPostAuthPath,
} = await import("../coverage/test-build/config/routes.js");

const {
  DASHBOARD_BOTTOM_ITEMS,
  DASHBOARD_NAV_GROUPS,
  DASHBOARD_PRIMARY_CTA,
} = await import("../coverage/test-build/config/dashboard-navigation.js");

const { getAuthOrigin, sanitizeInternalRedirect } = await import(
  "../coverage/test-build/lib/supabase/redirects.js"
);

const {
  mapAuthenticatedPasswordChangeError,
  mapSignInError,
  mapSignUpError,
} = await import("../coverage/test-build/lib/supabase/auth-errors.js");

const {
  MIN_PASSWORD_LENGTH,
  validateConfirmPassword,
  validateEmail,
  validateLoginPassword,
  validateNewPassword,
} = await import("../coverage/test-build/lib/validation/auth.js");

const {
  isSupportedCurrency,
  isSupportedLocale,
  validateOwnedAvatarPath,
  validateProfileFullName,
} = await import("../coverage/test-build/lib/validation/profile.js");

const { AVATAR_MAX_BYTES, inspectAvatarImageBuffer } = await import(
  "../coverage/test-build/lib/validation/avatar-image.js"
);

const { extractFirstName, getUserInitials } = await import(
  "../coverage/test-build/lib/dashboard/formatters.js"
);

test("route classification separates public, guest, lifecycle, protected, and API paths", () => {
  assert.deepEqual(
    [...PROTECTED_ROUTES],
    ["/dashboard", "/settings", "/designer", "/projects", "/wishlist", "/shopping-list", "/admin"],
  );
  assert.deepEqual(
    [...PROTECTED_API_ROUTES],
    ["/api/settings", "/api/projects", "/api/designer", "/api/budget", "/api/wishlists", "/api/shopping-lists", "/api/admin"],
  );
  assert.deepEqual([...GUEST_ONLY_ROUTES], ["/login", "/signup"]);
  assert.ok(AUTH_LIFECYCLE_ROUTES.includes("/reset-password"));
  assert.ok(AUTH_LIFECYCLE_ROUTES.includes("/auth/confirm"));

  assert.equal(isProtectedRoute("/dashboard"), true);
  assert.equal(isProtectedRoute("/settings"), true);
  assert.equal(isProtectedRoute("/designer"), true);
  assert.equal(
    isProtectedRoute(
      "/projects/11111111-1111-4111-8111-111111111111/rooms/22222222-2222-4222-8222-222222222222/designer",
    ),
    true,
  );
  assert.equal(isProtectedRoute("/"), false);

  assert.equal(isProtectedApiRoute("/api/settings/avatar"), true);
  assert.equal(
    isProtectedApiRoute(
      "/api/designer/projects/11111111-1111-4111-8111-111111111111/rooms/22222222-2222-4222-8222-222222222222/generations",
    ),
    true,
  );
  assert.equal(isGuestOnlyRoute("/login"), true);
  assert.equal(isGuestOnlyRoute("/reset-password"), false);

  assert.equal(isAuthNoStoreRoute("/dashboard"), true);
  assert.equal(isAuthNoStoreRoute("/settings"), true);
  assert.equal(isAuthNoStoreRoute("/designer"), true);
  assert.equal(isAuthNoStoreRoute("/api/settings/avatar"), true);
  assert.equal(isAuthNoStoreRoute("/api/designer/projects"), true);
  assert.equal(isAuthNoStoreRoute("/"), false);
});

test("sanitizeInternalRedirect blocks external URLs, encoded bypasses, traversal, and non-existent subpaths", () => {
  assert.equal(sanitizeInternalRedirect("/dashboard"), "/dashboard");
  assert.equal(
    sanitizeInternalRedirect("/settings?section=security"),
    "/settings?section=security",
  );
  assert.equal(isSupportedPostAuthPath("/dashboard"), true);
  assert.equal(isSupportedPostAuthPath("/settings"), true);
  assert.equal(isSupportedPostAuthPath("/designer"), true);
  assert.equal(
    isSupportedPostAuthPath(
      "/projects/11111111-1111-4111-8111-111111111111/rooms/22222222-2222-4222-8222-222222222222/designer",
    ),
    true,
  );
  assert.equal(
    isSupportedPostAuthPath(
      "/projects/11111111-1111-4111-8111-111111111111/rooms/22222222-2222-4222-8222-222222222222/designs/33333333-3333-4333-8333-333333333333",
    ),
    true,
  );
  assert.equal(
    isSupportedPostAuthPath(
      "/projects/11111111-1111-4111-8111-111111111111/rooms/22222222-2222-4222-8222-222222222222/designs/not-a-uuid",
    ),
    false,
  );
  assert.equal(isSupportedPostAuthPath("/projects/not-a-uuid/rooms/2/designer"), false);
  assert.equal(isSupportedPostAuthPath("/dashboard/nonexistent"), false);
  assert.equal(isSupportedPostAuthPath("/settings/admin"), false);

  const maliciousInputs = [
    "https://evil.example/phish",
    "http://localhost.evil.com/dashboard",
    "//evil.example/dashboard",
    "///evil.example",
    "/%2f/evil.example",
    "/%252f/evil.example",
    "/\\evil.example",
    "/dashboard@evil.example",
    "/dashboard/../../etc/passwd",
    "/dashboard\r\nSet-Cookie: a=b",
    "/login",
    "/dashboard/fake-subroute",
  ];

  for (const input of maliciousInputs) {
    assert.equal(
      sanitizeInternalRedirect(input, DEFAULT_AUTHENTICATED_ROUTE),
      DEFAULT_AUTHENTICATED_ROUTE,
      `Expected malicious/unsupported target to sanitize: ${input}`,
    );
  }
});

test("getAuthOrigin enforces explicit configured origins and rejects spoofed host headers in production", () => {
  const prevSiteUrl = process.env.NEXT_PUBLIC_SITE_URL;
  const prevNodeEnv = process.env.NODE_ENV;

  try {
    process.env.NEXT_PUBLIC_SITE_URL = "https://app.ruumivo.example/path";
    assert.equal(
      getAuthOrigin(new Headers({ host: "attacker.example" })),
      "https://app.ruumivo.example",
    );

    delete process.env.NEXT_PUBLIC_SITE_URL;
    process.env.NODE_ENV = "production";
    assert.equal(
      getAuthOrigin(new Headers({ host: "attacker.example" })),
      null,
    );
    assert.equal(
      getAuthOrigin(new Headers({ host: "127.0.0.1:3000" })),
      "http://127.0.0.1:3000",
    );
  } finally {
    if (prevSiteUrl === undefined) {
      delete process.env.NEXT_PUBLIC_SITE_URL;
    } else {
      process.env.NEXT_PUBLIC_SITE_URL = prevSiteUrl;
    }

    if (prevNodeEnv === undefined) {
      delete process.env.NODE_ENV;
    } else {
      process.env.NODE_ENV = prevNodeEnv;
    }
  }
});

test("authentication input validators preserve password characters and validate international profile names", () => {
  assert.equal(MIN_PASSWORD_LENGTH, 8);
  assert.equal(validateLoginPassword("  leading-and-trailing  "), undefined);
  assert.ok(validateLoginPassword(""));
  assert.ok(validateNewPassword("short"));
  assert.equal(validateConfirmPassword("abcdefgh", "abcdefgh"), undefined);
  assert.ok(validateConfirmPassword("abcdefgh", "abcdefgh "));
  assert.equal(validateEmail("aria.rao+test@example.co.in"), undefined);
  assert.ok(validateEmail("invalid-email"));

  assert.deepEqual(validateProfileFullName("  आरव शर्मा  "), {
    normalized: "आरव शर्मा",
  });
  assert.ok(validateProfileFullName("   ").error);
  assert.ok(validateProfileFullName("a".repeat(121)).error);
  assert.ok(validateProfileFullName("bad\u0007control").error);

  assert.equal(extractFirstName("  Meera Nair  "), "Meera");
  assert.equal(getUserInitials("Meera Nair"), "MN");
});

test("preferences and owned avatar paths enforce strict allowlists", () => {
  for (const code of ["INR", "USD", "EUR", "GBP"]) {
    assert.equal(isSupportedCurrency(code), true);
  }
  assert.equal(isSupportedCurrency("BTC"), false);

  for (const locale of ["en-IN", "en-US", "en-GB", "hi-IN"]) {
    assert.equal(isSupportedLocale(locale), true);
  }
  assert.equal(isSupportedLocale("es-ES"), false);

  const userA = "11111111-1111-4111-8111-111111111111";
  const userB = "22222222-2222-4222-8222-222222222222";
  const objId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";

  assert.equal(validateOwnedAvatarPath(`${userA}/${objId}.jpg`, userA), true);
  assert.equal(validateOwnedAvatarPath(`${userA}/${objId}.jpg`, userB), false);
  assert.equal(validateOwnedAvatarPath(`${userA}/../${objId}.jpg`, userA), false);
  assert.equal(validateOwnedAvatarPath(`/${userA}/${objId}.jpg`, userA), false);
  assert.equal(validateOwnedAvatarPath(`${userA}/${objId}.svg`, userA), false);
  assert.equal(
    validateOwnedAvatarPath(`https://example.com/${userA}/${objId}.jpg`, userA),
    false,
  );
});

test("inspectAvatarImageBuffer accepts valid JPEG/PNG/WebP and rejects SVG/polyglot/executables/oversized images", () => {
  const makePng = (width, height, extraLength = 24) => {
    const buf = new Uint8Array(Math.max(24, extraLength));
    buf.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a], 0);
    buf.set([0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52], 8);
    const view = new DataView(buf.buffer);
    view.setUint32(16, width, false);
    view.setUint32(20, height, false);
    return buf;
  };

  const makeJpeg = (width, height) =>
    new Uint8Array([
      0xff,
      0xd8,
      0xff,
      0xc0,
      0x00,
      0x0b,
      0x08,
      (height >> 8) & 0xff,
      height & 0xff,
      (width >> 8) & 0xff,
      width & 0xff,
      0x03,
      0x01,
      0x11,
      0x00,
      0xff,
      0xd9,
    ]);

  const makeWebp = (width, height) => {
    const buf = new Uint8Array(30);
    buf.set([0x52, 0x49, 0x46, 0x46], 0);
    buf.set([0x57, 0x45, 0x42, 0x50], 8);
    buf.set([0x56, 0x50, 0x38, 0x58], 12);
    buf[24] = (width - 1) & 0xff;
    buf[25] = ((width - 1) >> 8) & 0xff;
    buf[26] = ((width - 1) >> 16) & 0xff;
    buf[27] = (height - 1) & 0xff;
    buf[28] = ((height - 1) >> 8) & 0xff;
    buf[29] = ((height - 1) >> 16) & 0xff;
    return buf;
  };

  assert.equal(inspectAvatarImageBuffer(makePng(128, 128), "image/png").valid, true);
  assert.equal(inspectAvatarImageBuffer(makeJpeg(256, 256), "image/jpeg").valid, true);
  assert.equal(inspectAvatarImageBuffer(makeWebp(320, 320), "image/webp").valid, true);

  // Polyglot PNG with <script> embedded at offset 1200 must be rejected
  const polyglotPng = makePng(128, 128, 1500);
  polyglotPng.set(new TextEncoder().encode("<script>alert(1)</script>"), 1200);
  assert.equal(inspectAvatarImageBuffer(polyglotPng, "image/png").valid, false);

  assert.equal(
    inspectAvatarImageBuffer(
      new TextEncoder().encode('<svg xmlns="http://www.w3.org/2000/svg"></svg>'),
      "image/png",
    ).valid,
    false,
  );
  assert.equal(inspectAvatarImageBuffer(makePng(128, 128), "image/svg+xml").valid, false);
  assert.equal(
    inspectAvatarImageBuffer(new Uint8Array([0x4d, 0x5a, 0x90, 0x00]), "image/jpeg").valid,
    false,
  );
  assert.equal(
    inspectAvatarImageBuffer(new Uint8Array([0x7f, 0x45, 0x4c, 0x46]), "image/webp").valid,
    false,
  );
  assert.equal(inspectAvatarImageBuffer(makePng(16, 16), "image/png").valid, false);
  assert.equal(inspectAvatarImageBuffer(makePng(9000, 9000), "image/png").valid, false);
  assert.equal(inspectAvatarImageBuffer(new Uint8Array(AVATAR_MAX_BYTES + 1), "image/png").valid, false);
});

test("dashboard navigation accurately separates ready and pending routes", () => {
  assert.equal(DASHBOARD_PRIMARY_CTA.status, "pending");
  const allItems = [
    ...DASHBOARD_NAV_GROUPS.flatMap((group) => group.items),
    ...DASHBOARD_BOTTOM_ITEMS,
  ];
  const readyHrefs = allItems
    .filter((item) => item.status === "ready")
    .map((item) => item.href);

  assert.deepEqual(readyHrefs, [
    "/dashboard",
    "/designer",
    "/#explore-styles",
    "/#furniture",
    "/wishlist",
    "/shopping-list",
    "/settings",
  ]);
  for (const item of allItems.filter((entry) => entry.status === "pending")) {
    assert.equal(item.href, undefined);
    assert.ok(item.plannedRoute);
  }
});

test("auth error mapping avoids account enumeration and raw credential reflection", () => {
  assert.equal(
    mapSignInError({ code: "user_not_found", status: 400, name: "AuthApiError", __isAuthError: true }),
    "Invalid email address or password.",
  );
  const dup = mapSignUpError({ code: "user_already_exists", status: 422, name: "AuthApiError", __isAuthError: true });
  assert.equal(dup.ambiguousExistingAccount, true);
  assert.doesNotMatch(dup.message, /exists|already registered/i);

  const pwdErr = mapAuthenticatedPasswordChangeError({
    code: "invalid_credentials",
    status: 400,
    name: "AuthApiError",
    __isAuthError: true,
  });
  assert.equal(pwdErr.invalidCurrentPassword, true);
});
