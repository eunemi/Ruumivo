import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const MOBILE_ROOT = path.resolve(import.meta.dirname, "..");

const { createMobileAppConfig } = require(path.join(MOBILE_ROOT, ".test-dist/config/env.js"));
const { MobileApiClient } = require(path.join(MOBILE_ROOT, ".test-dist/services/api-client.js"));
const {
  ApiError,
  NetworkError,
  RequestTimeoutError,
} = require(path.join(MOBILE_ROOT, ".test-dist/services/errors.js"));
const { sanitizeLogValue } = require(path.join(MOBILE_ROOT, ".test-dist/utils/logger.js"));
const { describeLocalApiHostGuidance } = require(path.join(MOBILE_ROOT, ".test-dist/utils/platform.js"));

describe("PART 15.1 Mobile App Configuration & Security", () => {
  it("accepts valid development config and rejects HTTP/loopback in production", () => {
    const dev = createMobileAppConfig({
      EXPO_PUBLIC_APP_ENV: "development",
      EXPO_PUBLIC_API_BASE_URL: "http://10.0.2.2:8000",
      EXPO_PUBLIC_SUPABASE_URL: "https://example.supabase.co",
      EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_safe_test",
    });
    assert.equal(dev.errors.length, 0);
    assert.equal(dev.apiBaseUrl, "http://10.0.2.2:8000");

    const prodHttp = createMobileAppConfig({
      EXPO_PUBLIC_APP_ENV: "production",
      EXPO_PUBLIC_API_BASE_URL: "http://api.ruumivo.example",
    });
    assert.equal(prodHttp.apiBaseUrl, null);
    assert.ok(prodHttp.errors.some((e) => e.includes("HTTPS")));

    const prodLocal = createMobileAppConfig({
      EXPO_PUBLIC_APP_ENV: "production",
      EXPO_PUBLIC_API_BASE_URL: "https://localhost:8000",
    });
    assert.equal(prodLocal.apiBaseUrl, null);
    assert.ok(prodLocal.errors.some((e) => e.includes("localhost")));
  });

  it("rejects privileged service_role or secret Supabase keys in EXPO_PUBLIC env", () => {
    const secretPrefixed = createMobileAppConfig({
      EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "sb_secret_should_never_ship",
    });
    assert.equal(secretPrefixed.supabasePublishableKey, null);
    assert.equal(secretPrefixed.errors.length, 1);

    const fakeJwtPayload = Buffer.from(JSON.stringify({ role: "service_role" })).toString("base64url");
    const jwtCfg = createMobileAppConfig({
      EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY: `aaa.${fakeJwtPayload}.bbb`,
    });
    assert.equal(jwtCfg.supabasePublishableKey, null);
    assert.equal(jwtCfg.errors.length, 1);
  });

  it("sanitizes bearer tokens, sensitive keys, and signed URL query strings in logs", () => {
    const cleaned = sanitizeLogValue({
      authorization: "Bearer secret-jwt",
      signedUrl: "https://cdn.ruumivo.example/room.webp?token=xyz&sig=123",
      nested: { apiKey: "abc", ok: "visible" },
    });
    assert.equal(cleaned.authorization, "[REDACTED]");
    assert.equal(cleaned.signedUrl, "[REDACTED]");
    assert.equal(cleaned.nested.apiKey, "[REDACTED]");
    assert.equal(cleaned.nested.ok, "visible");

    const plainUrl = sanitizeLogValue("https://cdn.ruumivo.example/a.webp?token=abc");
    assert.equal(plainUrl, "https://cdn.ruumivo.example/a.webp?[REDACTED]");
  });

  it("provides platform-accurate local API host guidance without assuming localhost", () => {
    assert.ok(describeLocalApiHostGuidance("android").includes("10.0.2.2"));
    assert.ok(describeLocalApiHostGuidance("ios").includes("127.0.0.1"));
  });

  it("keeps app.config.ts free of startup device permissions and server secrets", () => {
    const cfgSrc = readFileSync(path.join(MOBILE_ROOT, "app.config.ts"), "utf8");
    assert.ok(cfgSrc.includes("permissions: []"));
    assert.ok(cfgSrc.includes("com.ruumivo.app"));
    assert.ok(cfgSrc.includes('scheme: "ruumivo"'));
    assert.equal(cfgSrc.includes("SERVICE_ROLE"), false);
    assert.equal(cfgSrc.includes("AI_IMAGE_API_KEY"), false);
  });

  it("never imports Next.js server modules or forbidden state libraries", () => {
    const pkg = JSON.parse(readFileSync(path.join(MOBILE_ROOT, "package.json"), "utf8"));
    const allDeps = { ...(pkg.dependencies ?? {}), ...(pkg.devDependencies ?? {}) };
    for (const banned of ["redux", "@reduxjs/toolkit", "zustand", "nativewind", "next"]) {
      assert.equal(banned in allDeps, false, `Unexpected dependency ${banned}`);
    }
  });
});

describe("PART 15.1 MobileApiClient", () => {
  it("normalizes /api/v1/health responses and API error envelopes", async () => {
    const okClient = new MobileApiClient({
      baseUrl: "https://api.ruumivo.example",
      fetchImpl: async (url) => {
        assert.equal(String(url), "https://api.ruumivo.example/api/v1/health");
        return new Response(
          JSON.stringify({ status: "ok", service: "ruumivo-api", version: "0.1.0" }),
          { status: 200, headers: { "content-type": "application/json" } },
        );
      },
    });
    const health = await okClient.checkHealth();
    assert.equal(health.status, "ok");
    assert.equal(health.service, "ruumivo-api");

    const errClient = new MobileApiClient({
      baseUrl: "https://api.ruumivo.example",
      fetchImpl: async () =>
        new Response(
          JSON.stringify({ error: { code: "UNAUTHORIZED", message: "Auth required." } }),
          { status: 401, headers: { "x-request-id": "req-123" } },
        ),
    });
    await assert.rejects(
      () => errClient.request("/api/v1/auth/me"),
      (err) => err instanceof ApiError && err.status === 401 && err.code === "UNAUTHORIZED" && err.requestId === "req-123",
    );
  });

  it("never retries failed mutations and handles timeouts and cancellations cleanly", async () => {
    let attempts = 0;
    const postClient = new MobileApiClient({
      baseUrl: "https://api.ruumivo.example",
      fetchImpl: async () => {
        attempts += 1;
        return new Response("", { status: 503 });
      },
    });
    await assert.rejects(
      () => postClient.request("/api/v1/projects", { method: "POST", body: { title: "Demo" } }),
      (err) => err instanceof ApiError && err.status === 503,
    );
    assert.equal(attempts, 1);

    const timeoutClient = new MobileApiClient({
      baseUrl: "https://api.ruumivo.example",
      defaultTimeoutMs: 30,
      fetchImpl: (_url, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(Object.assign(new Error("aborted"), { name: "AbortError" }));
          });
        }),
    });
    await assert.rejects(
      () => timeoutClient.checkHealth(),
      (err) => err instanceof RequestTimeoutError && err.timeoutMs === 30,
    );

    const ac = new AbortController();
    ac.abort();
    await assert.rejects(
      () => postClient.checkHealth(ac.signal),
      (err) => err instanceof NetworkError,
    );
  });

  it("rejects absolute URLs and unconfigured clients fail closed", async () => {
    const unconf = new MobileApiClient({ baseUrl: null });
    await assert.rejects(
      () => unconf.checkHealth(),
      (err) => err instanceof ApiError && err.code === "API_UNCONFIGURED",
    );

    const client = new MobileApiClient({ baseUrl: "https://api.ruumivo.example" });
    await assert.rejects(
      () => client.request("https://evil.example/steal"),
      (err) => err instanceof ApiError && err.code === "INVALID_API_PATH",
    );
  });
});
