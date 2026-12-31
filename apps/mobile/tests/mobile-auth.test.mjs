import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const MOBILE_ROOT = path.resolve(import.meta.dirname, "..");

const {
  MIN_PASSWORD_LENGTH,
  validateConfirmPassword,
  validateEmail,
  validateFullName,
  validateLoginPassword,
  validateNewPassword,
} = require(path.join(MOBILE_ROOT, ".test-dist/lib/auth/validation.js"));
const {
  mapPasswordResetRequestError,
  mapPasswordUpdateError,
  mapSignInError,
  mapSignUpError,
} = require(path.join(MOBILE_ROOT, ".test-dist/lib/auth/errors.js"));
const {
  parseAuthCallbackUrl,
  sanitizeMobileRedirect,
} = require(path.join(MOBILE_ROOT, ".test-dist/lib/auth/redirects.js"));
const {
  ChunkedKeyValueAdapter,
} = require(path.join(MOBILE_ROOT, ".test-dist/services/chunked-secure-adapter.js"));
const {
  AuthSessionManager,
} = require(path.join(MOBILE_ROOT, ".test-dist/services/auth-session-manager.js"));
const {
  AuthenticatedApiClient,
} = require(path.join(MOBILE_ROOT, ".test-dist/services/authenticated-api-client.js"));
const { ApiError } = require(path.join(MOBILE_ROOT, ".test-dist/services/errors.js"));

describe("PART 15.3 Auth Validation & Anti-Enumeration", () => {
  it("matches web password policy and Unicode name validation", () => {
    assert.equal(MIN_PASSWORD_LENGTH, 8);
    assert.equal(validateFullName("Arya Yadav"), undefined);
    assert.equal(validateFullName("आर्य यादव"), undefined);
    assert.ok(validateFullName("   "));
    assert.equal(validateEmail("user+tag@ruumivo.example"), undefined);
    assert.ok(validateEmail("bad-email"));
    assert.equal(validateLoginPassword("   "), undefined); // Never trim passwords.
    assert.ok(validateNewPassword("short"));
    assert.equal(validateNewPassword("validPass1!"), undefined);
    assert.ok(validateConfirmPassword("abc12345", "abc12346"));
  });

  it("maps Supabase errors without revealing account existence", () => {
    assert.equal(
      mapSignInError({ code: "user_not_found" }),
      "Invalid email address or password.",
    );
    const dup = mapSignUpError({ code: "user_already_exists" });
    assert.equal(dup.ambiguousExistingAccount, true);
    assert.doesNotMatch(dup.message, /already exists|already registered/i);
    assert.equal(mapPasswordResetRequestError({ code: "user_not_found" }), null);
    assert.equal(mapPasswordUpdateError({ code: "session_expired" }).sessionExpired, true);
  });
});

describe("PART 15.3 Deep Links & Redirect Safety", () => {
  it("blocks open redirects and accepts only allowlisted internal paths", () => {
    assert.equal(sanitizeMobileRedirect("/(tabs)/profile"), "/(tabs)/profile");
    assert.equal(sanitizeMobileRedirect("https://evil.example"), "/(tabs)");
    assert.equal(sanitizeMobileRedirect("//evil.example/foo"), "/(tabs)");
    assert.equal(sanitizeMobileRedirect("/unknown-route"), "/(tabs)");
    assert.equal(sanitizeMobileRedirect("/(tabs)\\evil"), "/(tabs)");
  });

  it("parses valid PKCE callbacks and rejects implicit tokens, wrong schemes, and errors", () => {
    const ok = parseAuthCallbackUrl("ruumivo://auth/callback?code=pkce_code_123456&type=recovery");
    assert.equal(ok.ok, true);
    if (ok.ok) {
      assert.equal(ok.flowType, "recovery");
      assert.equal(ok.code, "pkce_code_123456");
    }
    assert.equal(parseAuthCallbackUrl("https://evil.example/auth/callback?code=abcdefgh").ok, false);
    assert.equal(parseAuthCallbackUrl("ruumivo://other/path?code=abcdefgh").ok, false);
    assert.equal(parseAuthCallbackUrl("ruumivo://auth/callback#access_token=secret").ok, false);
    assert.equal(parseAuthCallbackUrl("ruumivo://auth/callback?error=access_denied").ok, false);
    assert.equal(parseAuthCallbackUrl("ruumivo://auth/callback?code=short").ok, false);
    assert.equal(parseAuthCallbackUrl("not-a-url").ok, false);
  });
});

describe("PART 15.3 Chunked Secure Storage, Session Manager & Authenticated API", () => {
  it("chunks >4KB sessions, reassembles cleanly, cleans stale chunks, and fails closed on corruption", async () => {
    const mem = new Map();
    const adapter = new ChunkedKeyValueAdapter({
      async getItemAsync(k) { return mem.get(k) ?? null; },
      async setItemAsync(k, v) { mem.set(k, v); },
      async deleteItemAsync(k) { mem.delete(k); },
    });

    const large = "S".repeat(4700);
    await adapter.setItem("sb-ruumivo-auth-token", large);
    assert.ok([...mem.keys()].some((k) => k.endsWith(".__chunks")));
    assert.equal(await adapter.getItem("sb-ruumivo-auth-token"), large);

    // Overwrite with smaller payload cleans up chunk keys.
    await adapter.setItem("sb-ruumivo-auth-token", "small-session");
    assert.equal(await adapter.getItem("sb-ruumivo-auth-token"), "small-session");
    assert.equal([...mem.keys()].some((k) => k.includes(".__c")), false);

    // Corrupt chunk fails closed and clears manifest.
    await adapter.setItem("sb-ruumivo-auth-token", large);
    mem.delete("sb-ruumivo-auth-token.__c1");
    assert.equal(await adapter.getItem("sb-ruumivo-auth-token"), null);
    assert.equal(mem.size, 0);

    // Oversized payload rejected.
    await assert.rejects(() => adapter.setItem("k", "X".repeat(1800 * 33)));
  });

  it("deduplicates concurrent token refreshes and isolates account switches", async () => {
    let refreshCalls = 0;
    const switches = [];
    let expiredCount = 0;
    const mgr = new AuthSessionManager({
      driver: {
        getAccessToken: async () => "tok-1",
        refreshSession: async () => {
          refreshCalls += 1;
          await new Promise((r) => setTimeout(r, 15));
          return { accessToken: "tok-2", userId: "user-b" };
        },
        signOut: async () => undefined,
      },
      onAccountChanged: (prev, next) => switches.push([prev, next]),
      onSessionExpired: () => { expiredCount += 1; },
    });
    mgr.trackUser("user-a");
    const [t1, t2] = await Promise.all([mgr.refreshAccessToken(), mgr.refreshAccessToken()]);
    assert.equal(t1, "tok-2");
    assert.equal(t2, "tok-2");
    assert.equal(refreshCalls, 1);
    assert.deepEqual(switches, [[null, "user-a"], ["user-a", "user-b"]]);

    await mgr.signOut();
    assert.deepEqual(switches[2], ["user-b", null]);
    assert.equal(expiredCount, 0);
  });

  it("retries GET once after 401 refresh but NEVER replays POST mutations", async () => {
    let getCalls = 0;
    let postCalls = 0;
    const mgr = new AuthSessionManager({
      driver: {
        getAccessToken: async () => (getCalls === 1 && postCalls === 0 ? "stale" : "fresh"),
        refreshSession: async () => ({ accessToken: "fresh", userId: "u1" }),
        signOut: async () => undefined,
      },
    });
    const client = new AuthenticatedApiClient({
      baseUrl: "https://api.ruumivo.example",
      sessionManager: mgr,
      fetchImpl: async (_url, init) => {
        if (init?.method === "POST") {
          postCalls += 1;
          return new Response(JSON.stringify({ error: { code: "UNAUTHORIZED", message: "expired" } }), { status: 401 });
        }
        getCalls += 1;
        if (getCalls === 1) {
          return new Response(JSON.stringify({ error: { code: "UNAUTHORIZED", message: "expired" } }), { status: 401 });
        }
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      },
    });

    const ok = await client.request("/api/v1/auth/me", { method: "GET" });
    assert.equal(ok.ok, true);
    assert.equal(getCalls, 2);

    await assert.rejects(
      () => client.request("/api/v1/projects", { method: "POST", body: { title: "X" } }),
      (err) => err instanceof ApiError && err.status === 401,
    );
    assert.equal(postCalls, 1);
  });

  it("forbids unencrypted AsyncStorage, aes-js, OAuth SDKs, and startup permissions", () => {
    const pkg = JSON.parse(readFileSync(path.join(MOBILE_ROOT, "package.json"), "utf8"));
    const deps = { ...(pkg.dependencies ?? {}), ...(pkg.devDependencies ?? {}) };
    for (const banned of ["@react-native-async-storage/async-storage", "aes-js", "expo-auth-session"]) {
      assert.equal(banned in deps, false, `Unexpected dependency ${banned}`);
    }
    assert.ok("expo-secure-store" in deps);
    assert.ok("@supabase/supabase-js" in deps);

    const cfg = readFileSync(path.join(MOBILE_ROOT, "app.config.ts"), "utf8");
    assert.ok(cfg.includes("permissions: []"));
    assert.ok(cfg.includes("expo-secure-store"));
  });
});
