import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("Complete Design-to-Shop Integration guardrails", () => {
  it("protects the unified room workspace route and workspace-summary proxy", () => {
    const routesSrc = readFileSync(path.join(WEB_ROOT, "src/config/routes.ts"), "utf8");
    assert.equal(routesSrc.includes('"/api/projects"'), true);
    assert.equal(routesSrc.includes("ROOM_WORKSPACE_PATH_PATTERN"), true);

    const proxySrc = readFileSync(
      path.join(WEB_ROOT, "src/app/api/projects/[projectId]/rooms/[roomId]/workspace-summary/route.ts"),
      "utf8",
    );
    assert.equal(proxySrc.includes("validateUuidParams"), true);
    assert.equal(proxySrc.includes("mutating: false"), true);
    assert.equal(proxySrc.includes("NEXT_PUBLIC_"), false);
  });

  it("keeps all room workspace modules free of browser persistence, XSS sinks, and fake export claims", () => {
    const files = [
      "src/types/room-workspace.ts",
      "src/lib/room-workspace/data.ts",
      "src/components/room-workspace/room-context-provider.tsx",
      "src/components/room-workspace/workspace-availability-notice.tsx",
      "src/components/room-workspace/room-journey-navigation.tsx",
      "src/components/room-workspace/room-progress-summary.tsx",
      "src/components/room-workspace/continue-room-journey-card.tsx",
      "src/components/room-workspace/room-design-overview.tsx",
      "src/components/room-workspace/room-furniture-summary.tsx",
      "src/components/room-workspace/room-budget-overview.tsx",
      "src/components/room-workspace/room-shopping-overview.tsx",
      "src/components/room-workspace/room-workspace.tsx",
      "src/app/(protected)/projects/[projectId]/rooms/[roomId]/page.tsx",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `Unexpected browser storage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `Unexpected session persistence in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `Unexpected NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `XSS sink in ${rel}`);
      assert.equal(src.includes("window.open"), false, `Unsafe window.open in ${rel}`);
    }

    const shoppingOverview = readFileSync(
      path.join(WEB_ROOT, "src/components/room-workspace/room-shopping-overview.tsx"),
      "utf8",
    );
    assert.equal(shoppingOverview.includes("Export & Secure Sharing"), true);

    const dataLoader = readFileSync(
      path.join(WEB_ROOT, "src/lib/room-workspace/data.ts"),
      "utf8",
    );
    assert.equal(dataLoader.includes('"not_implemented"'), true);
    assert.equal(dataLoader.includes("PART 14.12"), true);
  });
});
