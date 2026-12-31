import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const MOBILE_ROOT = path.resolve(import.meta.dirname, "..");

const {
  classifyStyleCategory,
  extractFirstName,
  formatAvailabilityLabel,
  formatFreshnessLabel,
  formatMoneyAmount,
  formatPersonalizedGreeting,
  formatRoomTypeLabel,
  formatWorkflowStatus,
  getSafeUserInitials,
  getTimeGreeting,
  isSafeExternalUrl,
  isSafeImageUrl,
} = require(path.join(MOBILE_ROOT, ".test-dist/utils/greeting.js"));

const {
  DASHBOARD_LIMITS,
  MobileDashboardService,
} = require(path.join(MOBILE_ROOT, ".test-dist/services/mobile-dashboard.js"));

const {
  HOME_QUICK_ACTIONS,
  MOBILE_PRIMARY_TABS,
} = require(path.join(MOBILE_ROOT, ".test-dist/config/navigation.js"));

const { MobileApiClient } = require(path.join(MOBILE_ROOT, ".test-dist/services/api-client.js"));
const { AuthenticatedApiClient } = require(
  path.join(MOBILE_ROOT, ".test-dist/services/authenticated-api-client.js"),
);
const { AuthSessionManager } = require(
  path.join(MOBILE_ROOT, ".test-dist/services/auth-session-manager.js"),
);

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function makeSessionManager(token = "jwt-user-a", userId = "user-a") {
  return new AuthSessionManager({
    driver: {
      getAccessToken: async () => token,
      refreshSession: async () => ({ accessToken: null, userId }),
      signOut: async () => undefined,
    },
  });
}

function sampleProject(id, title, updatedAt = "2026-12-30T10:00:00Z") {
  return {
    id,
    user_id: "user-a",
    title,
    description: null,
    status: "active",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: updatedAt,
  };
}

function sampleRoom(id, projectId, name, hasImage = true, updatedAt = "2026-12-30T12:00:00Z") {
  return {
    id,
    project_id: projectId,
    name,
    room_type: "living_room",
    original_image_path: hasImage ? `user-a/${projectId}/${id}/orig.jpg` : null,
    preferred_style_id: null,
    currency: "INR",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: updatedAt,
  };
}

describe("PART 15.4 Greeting, Fallback, Status & Safe URL Utilities", () => {
  it("computes local time greetings and safe personalized names without hardcoding", () => {
    assert.equal(getTimeGreeting(new Date(2026, 0, 1, 8, 0)), "Good morning");
    assert.equal(getTimeGreeting(new Date(2026, 0, 1, 14, 0)), "Good afternoon");
    assert.equal(getTimeGreeting(new Date(2026, 0, 1, 19, 0)), "Good evening");
    assert.equal(getTimeGreeting(new Date(2026, 0, 1, 23, 0)), "Welcome back");

    assert.equal(
      formatPersonalizedGreeting("Priya Nair", new Date(2026, 0, 1, 9, 0)),
      "Good morning, Priya.",
    );
    assert.equal(
      formatPersonalizedGreeting("  आर्य   शर्मा ", new Date(2026, 0, 1, 9, 0)),
      "Good morning, आर्य.",
    );
    assert.equal(
      formatPersonalizedGreeting("   ", new Date(2026, 0, 1, 9, 0)),
      "Good morning.",
    );
    assert.equal(extractFirstName("Maya\nPatel"), "Maya");
  });

  it("computes safe Unicode initials and falls back cleanly", () => {
    assert.equal(getSafeUserInitials("Priya Nair"), "PN");
    assert.equal(getSafeUserInitials("Rohan"), "R");
    assert.equal(getSafeUserInitials("आर्य यादव"), "आय");
    assert.equal(getSafeUserInitials("", "dev@ruumivo.example"), "D");
    assert.equal(getSafeUserInitials(null, null), "R");
  });

  it("formats honest room workflow statuses without percentages", () => {
    assert.equal(
      formatWorkflowStatus({ projectStatus: "archived", hasImage: true, designCount: 2 }),
      "Archived",
    );
    assert.equal(
      formatWorkflowStatus({ projectStatus: "active", hasImage: true, designCount: 2 }),
      "2 designs ready",
    );
    assert.equal(
      formatWorkflowStatus({ projectStatus: "active", hasImage: true, designCount: 0 }),
      "Photo ready",
    );
    assert.equal(
      formatWorkflowStatus({ projectStatus: "draft", hasImage: false, designCount: null }),
      "Awaiting photo",
    );
    assert.doesNotMatch(
      formatWorkflowStatus({ projectStatus: "active", hasImage: true, designCount: 1 }),
      /%/,
    );
    assert.equal(formatRoomTypeLabel("home_office"), "Home Office");
    assert.equal(classifyStyleCategory("indian_heritage"), "Indian Styles");
    assert.equal(classifyStyleCategory("contemporary"), "Contemporary Aesthetics");
    assert.equal(formatAvailabilityLabel("in_stock"), "In stock");
    assert.equal(formatMoneyAmount("14999.50"), "14,999.50");
    assert.equal(formatMoneyAmount(-10), null);
    assert.match(formatFreshnessLabel("stale", "2026-10-01T00:00:00Z"), /Older price/);
  });

  it("validates image and external URLs strictly", () => {
    assert.equal(
      isSafeImageUrl("https://cdn.ruumivo.example/thumb.webp?sig=abc"),
      "https://cdn.ruumivo.example/thumb.webp?sig=abc",
    );
    assert.equal(isSafeImageUrl("http://insecure.example/a.jpg"), null);
    assert.equal(
      isSafeImageUrl("http://127.0.0.1:8000/a.jpg", { allowLoopbackHttp: true }),
      "http://127.0.0.1:8000/a.jpg",
    );
    assert.equal(isSafeImageUrl("javascript:alert(1)"), null);
    assert.equal(isSafeImageUrl("data:image/png;base64,aaaa"), null);
    assert.equal(isSafeImageUrl("file:///etc/passwd"), null);
    assert.equal(isSafeImageUrl("https://user:pass@cdn.ruumivo.example/a.jpg"), null);
    assert.equal(isSafeExternalUrl("http://127.0.0.1:8000/product"), null);
  });
});

describe("PART 15.4 MobileDashboardService Real API Orchestration & Isolation", () => {
  it("loads bounded sections, prefers product thumbnails, sends zero Bearer on public endpoints, and triggers zero POST/AI calls", async () => {
    const authCalls = [];
    const publicCalls = [];

    const authApi = new AuthenticatedApiClient({
      baseUrl: "https://api.ruumivo.example",
      sessionManager: makeSessionManager("tok-a", "user-a"),
      fetchImpl: async (url, init) => {
        authCalls.push({ url: String(url), method: init?.method ?? "GET", headers: init?.headers });
        const u = new URL(String(url));
        if (u.pathname === "/api/v1/projects") {
          return jsonResponse({
            items: [
              sampleProject("p1", "Bandra Flat"),
              sampleProject("p2", "Jaipur Study", "2026-12-28T10:00:00Z"),
              sampleProject("p3", "Goa Villa", "2026-12-27T10:00:00Z"),
              sampleProject("p4", "Delhi Loft", "2026-12-26T10:00:00Z"),
            ],
            pagination: { page: 1, limit: 6, total: 4, total_pages: 1, has_next: false, has_previous: false },
          });
        }
        if (u.pathname.endsWith("/rooms")) {
          const pid = u.pathname.split("/")[4];
          return jsonResponse({
            items: pid === "p1" ? [sampleRoom("r1", "p1", "Living Room", true)] : [],
            pagination: { page: 1, limit: 3, total: pid === "p1" ? 1 : 0, total_pages: 1, has_next: false, has_previous: false },
          });
        }
        if (u.pathname.endsWith("/r1/image")) {
          return jsonResponse({
            room_id: "r1",
            image_url: "https://storage.ruumivo.example/room-r1.jpg?token=short",
            expires_in: 300,
          });
        }
        if (u.pathname.endsWith("/r1/designs")) {
          return jsonResponse({
            items: [
              {
                design_id: "d1",
                generation_id: "g1",
                source_image_version_id: "v1",
                interior_style: "Modern Indian",
                width: 1024,
                height: 768,
                content_type: "image/jpeg",
                geometry_validation_status: "passed",
                availability_status: "available",
                is_saved: true,
                created_at: "2026-12-30T15:00:00Z",
              },
            ],
            pagination: { page: 1, limit: 4, total: 1, total_pages: 1, has_next: false, has_previous: false },
          });
        }
        if (u.pathname.endsWith("/designs/d1/image")) {
          return jsonResponse({
            design_id: "d1",
            signed_url: "https://storage.ruumivo.example/design-d1.jpg?token=short",
            content_type: "image/jpeg",
            expires_in_seconds: 300,
            availability_status: "available",
          });
        }
        return jsonResponse({}, 404);
      },
    });

    const publicApi = new MobileApiClient({
      baseUrl: "https://api.ruumivo.example",
      fetchImpl: async (url, init) => {
        publicCalls.push({ url: String(url), method: init?.method ?? "GET", headers: init?.headers });
        if (String(url).includes("/catalogue/styles")) {
          return jsonResponse({
            items: [
              {
                id: "s1",
                slug: "modern-indian",
                name: "Modern Indian",
                description: "Warm teak and brass accents.",
                category: "indian",
                sort_order: 1,
                eligible_product_count: 5,
              },
            ],
          });
        }
        return jsonResponse({
          items: [
            {
              id: "prod-1",
              slug: "teak-sofa",
              name: "Teak Lounge Sofa",
              category: { id: "c1", slug: "sofas", name: "Sofas" },
              brand: { id: "b1", slug: "studio-a", name: "Studio A" },
              primary_image: {
                alt_text: "Teak Lounge Sofa",
                thumbnail_url: "https://cdn.ruumivo.example/sofa-thumb.webp",
                card_url: "https://cdn.ruumivo.example/sofa-card.webp",
                full_url: "https://cdn.ruumivo.example/sofa-full.webp",
                expires_in: 300,
              },
              price_summary: {
                currency: "INR",
                minimum_eligible_price: "29999.00",
                maximum_eligible_price: "34999.00",
                eligible_offer_count: 2,
                eligible_retailer_count: 2,
                price_freshness: "fresh",
                last_observed_at: "2026-12-30T09:00:00Z",
                is_purchasable: true,
              },
              availability_summary: {
                status: "in_stock",
                freshness: "fresh",
                eligible_offer_count: 2,
                eligible_retailer_count: 2,
                last_observed_at: "2026-12-30T09:00:00Z",
              },
              primary_offer: {
                product_url: "https://retailer.example/teak-sofa",
                retailer: { name: "Verified Store" },
              },
              updated_at: "2026-12-30T09:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          limit: DASHBOARD_LIMITS.discoveryProducts,
          total_pages: 1,
          currency: "INR",
        });
      },
    });

    const service = new MobileDashboardService({
      authenticatedApi: authApi,
      publicApi,
    });

    const snap = await service.load({ userId: "user-a", currency: "INR" });
    assert.ok(snap);
    assert.equal(snap.ownerUserId, "user-a");
    assert.equal(snap.recentProjects.status, "ready");
    assert.equal(snap.recentProjects.items.length, 4);
    // Top 3 projects expanded -> server total recorded; 4th project remains null (never fabricated 0!).
    assert.equal(snap.recentProjects.items[0].roomCount, 1);
    assert.equal(snap.recentProjects.items[1].roomCount, 0);
    assert.equal(snap.recentProjects.items[3].roomCount, null);

    assert.equal(snap.continueDesigning.status, "ready");
    assert.equal(snap.continueDesigning.items[0].workflowStatusLabel, "1 design ready");
    assert.equal(
      snap.continueDesigning.items[0].thumbnailUrl,
      "https://storage.ruumivo.example/room-r1.jpg?token=short",
    );

    assert.equal(snap.savedDesigns.status, "ready");
    assert.equal(snap.savedDesigns.items[0].designId, "d1");

    assert.equal(snap.interiorStyles.status, "ready");
    assert.equal(snap.interiorStyles.items[0].categoryLabel, "Indian Styles");

    assert.equal(snap.furnitureDiscovery.status, "ready");
    // Compact derivative selected instead of full_url.
    assert.equal(
      snap.furnitureDiscovery.items[0].imageUrl,
      "https://cdn.ruumivo.example/sofa-thumb.webp",
    );

    // Zero POST/PUT/PATCH/DELETE and zero Authorization header on public catalogue calls.
    for (const c of [...authCalls, ...publicCalls]) {
      assert.equal(c.method, "GET", `Unexpected method ${c.method} to ${c.url}`);
      assert.doesNotMatch(c.url, /\/generations|\/customize|\/recognition/);
    }
    for (const c of publicCalls) {
      assert.equal(c.headers?.Authorization, undefined);
    }
    assert.ok(authCalls.every((c) => c.headers?.Authorization === "Bearer tok-a"));
  });

  it("isolates partial failures and handles empty new-user projects honestly", async () => {
    const authApi = new AuthenticatedApiClient({
      baseUrl: "https://api.ruumivo.example",
      sessionManager: makeSessionManager(),
      fetchImpl: async () =>
        jsonResponse({
          items: [],
          pagination: { page: 1, limit: 6, total: 0, total_pages: 0, has_next: false, has_previous: false },
        }),
    });
    const publicApi = new MobileApiClient({
      baseUrl: "https://api.ruumivo.example",
      fetchImpl: async () =>
        jsonResponse({ error: { code: "CATALOGUE_UNAVAILABLE", message: "down" } }, 503),
    });

    const service = new MobileDashboardService({ authenticatedApi: authApi, publicApi });
    const snap = await service.load({ userId: "user-a" });
    assert.ok(snap);
    assert.equal(snap.recentProjects.status, "empty");
    assert.equal(snap.continueDesigning.status, "empty");
    assert.equal(snap.savedDesigns.status, "empty");
    assert.equal(snap.interiorStyles.status, "error");
    assert.equal(snap.furnitureDiscovery.status, "error");
    assert.equal(snap.isOffline, false);
  });

  it("detects offline network errors and 401 session expiration cleanly", async () => {
    const offlineAuth = new AuthenticatedApiClient({
      baseUrl: "https://api.ruumivo.example",
      sessionManager: makeSessionManager(),
      fetchImpl: async () => {
        throw new TypeError("Network request failed");
      },
    });
    const svc1 = new MobileDashboardService({ authenticatedApi: offlineAuth, publicApi: null });
    const offSnap = await svc1.load({ userId: "user-a" });
    assert.ok(offSnap);
    assert.equal(offSnap.isOffline, true);
    assert.equal(offSnap.recentProjects.status, "offline");

    const expiredAuth = new AuthenticatedApiClient({
      baseUrl: "https://api.ruumivo.example",
      sessionManager: makeSessionManager(),
      fetchImpl: async () =>
        jsonResponse({ error: { code: "UNAUTHORIZED", message: "expired" } }, 401),
    });
    const svc2 = new MobileDashboardService({ authenticatedApi: expiredAuth, publicApi: null });
    const expSnap = await svc2.load({ userId: "user-a" });
    assert.ok(expSnap);
    assert.equal(expSnap.sessionExpired, true);
    assert.equal(svc2.getSnapshotForUser("user-a"), null);
  });

  it("deduplicates concurrent loads, cancels stale requests, and isolates account switches", async () => {
    let calls = 0;
    let releaseFirst;
    let markStarted;
    const gate = new Promise((resolve) => {
      releaseFirst = resolve;
    });
    const started = new Promise((resolve) => {
      markStarted = resolve;
    });

    const authApi = new AuthenticatedApiClient({
      baseUrl: "https://api.ruumivo.example",
      sessionManager: makeSessionManager(),
      fetchImpl: async (url) => {
        calls += 1;
        if (calls === 1) {
          markStarted();
          await gate;
        }
        return jsonResponse({
          items: [sampleProject("p-a", String(url))],
          pagination: { page: 1, limit: 6, total: 1, total_pages: 1, has_next: false, has_previous: false },
        });
      },
    });
    const service = new MobileDashboardService({ authenticatedApi: authApi, publicApi: null });

    const p1 = service.load({ userId: "user-a" });
    const p2 = service.load({ userId: "user-a" });
    try {
      assert.equal(p1, p2); // In-flight deduplication!
      await started; // Wait until fetchImpl is genuinely in-flight.
    } finally {
      // Switch accounts while User A's request is in-flight; response must be discarded!
      service.resetForUser("user-b");
      releaseFirst();
    }
    const resA = await p1;
    assert.equal(resA, null);
    assert.equal(calls, 1);
    assert.equal(service.getSnapshotForUser("user-a"), null);
    assert.equal(service.getSnapshotForUser("user-b"), null);
    assert.equal(await service.refreshRoomThumbnail("user-a", "p1", "r1"), null);

    // Caller abort discards cleanly.
    const ac = new AbortController();
    ac.abort();
    assert.equal(await service.load({ userId: "user-b", signal: ac.signal }), null);
  });
});

describe("PART 15.4 Navigation, Components & Security Guardrails", () => {
  it("exports all 15 required home and navigation components without forbidden APIs", () => {
    const homeDir = path.join(MOBILE_ROOT, "src/components/home");
    const navDir = path.join(MOBILE_ROOT, "src/components/navigation");
    const expectedFiles = [
      path.join(homeDir, "mobile-home-screen.tsx"),
      path.join(homeDir, "mobile-app-header.tsx"),
      path.join(homeDir, "personalized-greeting.tsx"),
      path.join(homeDir, "featured-design-card.tsx"),
      path.join(homeDir, "quick-action-grid.tsx"),
      path.join(homeDir, "continue-designing-card.tsx"),
      path.join(homeDir, "recent-project-card.tsx"),
      path.join(homeDir, "interior-style-carousel.tsx"),
      path.join(homeDir, "saved-design-preview.tsx"),
      path.join(homeDir, "furniture-discovery-carousel.tsx"),
      path.join(homeDir, "home-section-header.tsx"),
      path.join(homeDir, "home-screen-skeleton.tsx"),
      path.join(homeDir, "home-screen-empty-state.tsx"),
      path.join(homeDir, "home-screen-error-state.tsx"),
      path.join(navDir, "mobile-bottom-tab-bar.tsx"),
    ];
    for (const file of expectedFiles) {
      assert.equal(existsSync(file), true, `Missing required component file: ${file}`);
      const content = readFileSync(file, "utf8");
      const codeOnly = content.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
      assert.doesNotMatch(codeOnly, /AsyncStorage|localStorage|sessionStorage/);
      assert.doesNotMatch(codeOnly, /expo-location|requestForegroundPermissionsAsync/);
      assert.doesNotMatch(codeOnly, /Good morning,\s*Arya/i);
      assert.doesNotMatch(codeOnly, /\bbell\b|NotificationButton|Notifications/i);
    }

    const tabsLayout = readFileSync(path.join(MOBILE_ROOT, "app/(tabs)/_layout.tsx"), "utf8");
    assert.match(tabsLayout, /useProtectedRoute/);
    assert.match(tabsLayout, /backBehavior="history"/);
    assert.match(tabsLayout, /MobileBottomTabBar/);
    assert.match(tabsLayout, /status === "recovery"/);

    assert.deepEqual(
      MOBILE_PRIMARY_TABS.map((t) => t.name),
      ["index", "projects", "design", "discover", "profile"],
    );
    assert.equal(MOBILE_PRIMARY_TABS.filter((t) => t.featured).length, 1);
    assert.equal(MOBILE_PRIMARY_TABS.find((t) => t.featured)?.name, "design");

    // Ensure unavailable quick actions are explicitly marked disabled.
    const unavailable = HOME_QUICK_ACTIONS.filter((a) => !a.available);
    assert.equal(unavailable.length, 4);
    assert.ok(unavailable.every((a) => a.statusLabel === "Soon" && !a.href));

    const tabFiles = readdirSync(path.join(MOBILE_ROOT, "app/(tabs)")).filter((f) =>
      f.endsWith(".tsx"),
    );
    assert.deepEqual(
      tabFiles.sort(),
      ["_layout.tsx", "design.tsx", "discover.tsx", "index.tsx", "profile.tsx", "projects.tsx"],
    );

    const cfg = readFileSync(path.join(MOBILE_ROOT, "app.config.ts"), "utf8");
    assert.ok(cfg.includes("permissions: []"));
    assert.ok(cfg.includes("ACCESS_FINE_LOCATION"));
    assert.ok(cfg.includes("POST_NOTIFICATIONS"));
  });
});
