import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const hotspots = require("../coverage/test-build/lib/designer/hotspots.js");

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 13.13 Interactive Furniture Hotspots & Recommendations helpers", () => {
  it("computes contained image rectangles accurately across aspect ratios and letterboxing", () => {
    // Wide image (16:9) inside 4:3 container -> letterboxed top and bottom
    const wide = hotspots.computeContainedImageRect({
      containerWidth: 800,
      containerHeight: 600,
      naturalWidth: 1600,
      naturalHeight: 900,
    });
    assert.ok(wide);
    assert.equal(wide.left, 0);
    assert.equal(wide.width, 800);
    assert.equal(wide.height, 450);
    assert.equal(wide.top, 75);

    // Tall portrait image (3:4) inside 4:3 container -> letterboxed left and right
    const tall = hotspots.computeContainedImageRect({
      containerWidth: 800,
      containerHeight: 600,
      naturalWidth: 900,
      naturalHeight: 1200,
    });
    assert.ok(tall);
    assert.equal(tall.top, 0);
    assert.equal(tall.height, 600);
    assert.equal(tall.width, 450);
    assert.equal(tall.left, 175);

    // Invalid dimensions return null (never NaN/Infinity)
    assert.equal(
      hotspots.computeContainedImageRect({
        containerWidth: 0,
        containerHeight: 600,
        naturalWidth: 800,
        naturalHeight: 600,
      }),
      null,
    );
  });

  it("projects normalized anchors strictly inside letterboxed content rect and scales for zoom", () => {
    const rect1x = hotspots.computeContainedImageRect({
      containerWidth: 800,
      containerHeight: 600,
      naturalWidth: 1600,
      naturalHeight: 900,
    });
    // Anchor at top-left edge (0, 0) must stay inside letterboxed area + marker padding
    const edgePt = hotspots.projectHotspotToContainerPixels({
      anchorX: 0,
      anchorY: 0,
      rect: rect1x,
      markerPaddingPx: 22,
    });
    assert.ok(edgePt);
    assert.ok(edgePt.x >= rect1x.left + 22);
    assert.ok(edgePt.y >= rect1x.top + 22);

    // Zoom 2x doubles rendered dimensions and keeps center proportional
    const rect2x = hotspots.computeContainedImageRect({
      containerWidth: 1600,
      containerHeight: 1200,
      naturalWidth: 1600,
      naturalHeight: 900,
    });
    const c1 = hotspots.projectHotspotToContainerPixels({
      anchorX: 0.25,
      anchorY: 0.5,
      rect: rect1x,
    });
    const c2 = hotspots.projectHotspotToContainerPixels({
      anchorX: 0.25,
      anchorY: 0.5,
      rect: rect2x,
    });
    assert.equal(c2.x, c1.x * 2);
    assert.equal(c2.y, c1.y * 2);
  });

  it("separates overlapping hotspot markers deterministically without exiting image bounds", () => {
    const rect = { left: 100, top: 50, width: 600, height: 400 };
    const separated = hotspots.resolveOverlappingHotspots({
      points: [
        { objectId: "obj-1", x: 300, y: 200 },
        { objectId: "obj-2", x: 300, y: 200 },
      ],
      rect,
      minDistancePx: 38,
      markerPaddingPx: 22,
    });
    const dist = Math.hypot(
      separated[1].x - separated[0].x,
      separated[1].y - separated[0].y,
    );
    assert.ok(dist >= 36);
    for (const pt of separated) {
      assert.ok(pt.x >= rect.left + 22 && pt.x <= rect.left + rect.width - 22);
      assert.ok(pt.y >= rect.top + 22 && pt.y <= rect.top + rect.height - 22);
    }
  });

  it("validates bounding boxes, view keys, URL object params, and currency formatting", () => {
    assert.ok(
      hotspots.validateNormalizedBoundingBox({
        x: 0.1,
        y: 0.2,
        width: 0.4,
        height: 0.5,
      }),
    );
    assert.equal(
      hotspots.validateNormalizedBoundingBox({
        x: 0.8,
        y: 0.1,
        width: 0.4,
        height: 0.2,
      }),
      null,
    );
    assert.equal(hotspots.validateNormalizedBoundingBox(null), null);
    assert.equal(hotspots.isValidRecommendationView("budget_friendly"), true);
    assert.equal(hotspots.isValidRecommendationView("fake_view"), false);
    assert.equal(hotspots.parseSelectedObjectParam("sofa-1"), "sofa-1");
    assert.equal(hotspots.parseSelectedObjectParam("../admin"), null);
    assert.ok(hotspots.formatMoneyEstimate("32000.50", "INR").includes("32,000.5"));
    assert.equal(hotspots.formatMoneyEstimate(null, "INR"), null);
  });

  it("keeps Shop Your Design components & routes free of browser storage, NEXT_PUBLIC_, and unsafe patterns", () => {
    const files = [
      "src/components/designer/shop/furniture-hotspot.tsx",
      "src/components/designer/shop/furniture-hotspot-layer.tsx",
      "src/components/designer/shop/interactive-design-image.tsx",
      "src/components/designer/shop/furniture-object-list.tsx",
      "src/components/designer/shop/furniture-recommendation-panel.tsx",
      "src/components/designer/shop/design-furnishing-summary.tsx",
      "src/components/designer/shop/shop-your-design-section.tsx",
      "src/app/api/designer/designs/[designId]/furniture-recommendations/route.ts",
      "src/app/api/designer/designs/[designId]/furniture-objects/[objectId]/recommendations/route.ts",
      "src/app/api/designer/designs/[designId]/furniture-summary/estimate/route.ts",
    ];
    for (const rel of files) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("localStorage"), false, `localStorage found in ${rel}`);
      assert.equal(src.includes("sessionStorage"), false, `sessionStorage found in ${rel}`);
      assert.equal(src.includes("NEXT_PUBLIC_"), false, `NEXT_PUBLIC_ found in ${rel}`);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false, `dangerouslySetInnerHTML found in ${rel}`);
    }

    const estRoute = readFileSync(
      path.join(
        WEB_ROOT,
        "src/app/api/designer/designs/[designId]/furniture-summary/estimate/route.ts",
      ),
      "utf8",
    );
    assert.equal(estRoute.includes("mutating: true"), true);
    assert.equal(estRoute.includes("validateUuidParams"), true);

    const hotspotSrc = readFileSync(
      path.join(WEB_ROOT, "src/components/designer/shop/furniture-hotspot.tsx"),
      "utf8",
    );
    assert.equal(hotspotSrc.includes("h-11 w-11"), true); // >= 44x44px touch target
    assert.equal(hotspotSrc.includes("aria-pressed"), true);
    assert.equal(hotspotSrc.includes("motion-reduce:transition-none"), true);
  });
});
