import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const routes = require("../coverage/test-build/config/routes.js");

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 14.1 Room Customization foundation routes & guardrails", () => {
  it("protects and allowlists /projects/[id]/rooms/[id]/designs/[id]/customize", () => {
    const validPath =
      "/projects/00000000-0000-4000-8000-000000000001/rooms/00000000-0000-4000-8000-000000000002/designs/00000000-0000-4000-8000-000000000003/customize";
    assert.equal(routes.isProtectedRoute(validPath), true);
    assert.equal(routes.isSupportedPostAuthPath(validPath), true);
    assert.equal(
      routes.isSupportedPostAuthPath("/projects/not-a-uuid/rooms/x/designs/y/customize"),
      false,
    );
  });

  it("keeps customization components & proxy routes free of browser storage, NEXT_PUBLIC_, and simulated edits", () => {
    const files = [
      "src/types/customization.ts",
      "src/components/designer/customization/customization-availability-notice.tsx",
      "src/components/designer/customization/customization-toolbar.tsx",
      "src/components/designer/customization/design-revision-selector.tsx",
      "src/components/designer/customization/customization-workspace.tsx",
      "src/app/api/designer/designs/[designId]/customization-sessions/route.ts",
      "src/app/api/designer/customization-sessions/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/revisions/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/current-revision/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/archive/route.ts",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML in ${rel}`);
    }

    const toolbar = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/customization/customization-toolbar.tsx"),
      "utf8",
    );
    assert.equal(toolbar.includes("aria-disabled=\"true\""), true);
    assert.equal(toolbar.includes("Execution Disabled"), true);

    for (const mut of [
      "src/app/api/designer/designs/[designId]/customization-sessions/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/current-revision/route.ts",
      "src/app/api/designer/customization-sessions/[sessionId]/archive/route.ts",
    ]) {
      const src = readFileSync(path.join(WEB_ROOT, mut), "utf8");
      assert.equal(src.includes("mutating: true"), true, `Missing CSRF guard in ${mut}`);
      assert.equal(src.includes("validateUuidParams"), true, `Missing UUID check in ${mut}`);
    }
  });
});
