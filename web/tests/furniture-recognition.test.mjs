import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const helper = require("../coverage/test-build/lib/designer/furniture-recognition.js");

const WEB_ROOT = path.resolve(import.meta.dirname, "..");

describe("PART 13.12 AI Furniture Recognition & Catalogue Matching frontend helpers & guardrails", () => {
  it("validates recognized object IDs safely", () => {
    assert.equal(helper.isValidRecognizedObjectId("obj-1_sofa"), true);
    assert.equal(helper.isValidRecognizedObjectId("../secrets"), false);
    assert.equal(helper.isValidRecognizedObjectId("obj/1"), false);
    assert.equal(helper.isValidRecognizedObjectId(""), false);
    assert.equal(helper.isValidRecognizedObjectId("a".repeat(65)), false);
  });

  it("validates and normalizes optional budget inputs without silently coercing invalid strings", () => {
    assert.equal(helper.isBudgetFilterValid(""), true);
    assert.equal(helper.normalizeBudgetFilterInput("   "), null);
    assert.equal(helper.isBudgetFilterValid("40000"), true);
    assert.equal(helper.normalizeBudgetFilterInput("40000.50"), "40000.50");
    assert.equal(helper.isBudgetFilterValid("-500"), false);
    assert.equal(helper.normalizeBudgetFilterInput("-500"), null);
    assert.equal(helper.isBudgetFilterValid("40k"), false);
    assert.equal(helper.normalizeBudgetFilterInput("12.345"), null);
  });

  it("uses honest non-exact classification labels and never emits fake similarity percentages", () => {
    for (const cls of [
      "strong_candidate",
      "similar_candidate",
      "alternative_candidate",
      "insufficient_evidence",
    ]) {
      const meta = helper.getMatchClassificationMeta(cls);
      assert.ok(meta.label.length > 0);
      assert.equal(meta.label.includes("%"), false);
      assert.equal(/exact match/i.test(meta.label), false);
    }

    assert.equal(
      helper.isWithinSelectedBudget([
        { factor: "budget", status: "matched", detail: "Within selected budget." },
      ]),
      true,
    );
    assert.equal(
      helper.isWithinSelectedBudget([
        { factor: "budget", status: "warning", detail: "Exceeds selected budget." },
      ]),
      false,
    );
  });

  it("keeps DiscoverFurnitureSection free of browser storage, NEXT_PUBLIC_ overrides, hotspots, and fake percentages", () => {
    const src = readFileSync(
      path.join(
        WEB_ROOT,
        "src/components/designer/discover-furniture-section.tsx",
      ),
      "utf8",
    );
    assert.equal(src.includes("localStorage"), false);
    assert.equal(src.includes("sessionStorage"), false);
    assert.equal(src.includes("NEXT_PUBLIC_"), false);
    assert.equal(src.includes("dangerouslySetInnerHTML"), false);
    assert.equal(src.includes("FurnitureProductCard"), true);
    assert.equal(src.includes("ProductPreviewDialog"), true);
    assert.equal(src.includes("Discover Furniture from This Design"), true);
  });

  it("protects all PART 13.12 proxy routes with UUID validation and mutating CSRF checks", () => {
    const mutatingRoutes = [
      "src/app/api/designer/designs/[designId]/furniture-recognition/route.ts",
      "src/app/api/designer/designs/[designId]/furniture-matches/refresh/route.ts",
    ];
    for (const rel of mutatingRoutes) {
      const src = readFileSync(path.join(WEB_ROOT, rel), "utf8");
      assert.equal(src.includes("validateUuidParams"), true);
      assert.equal(src.includes("mutating: true"), true);
      assert.equal(src.includes("NEXT_PUBLIC_"), false);
    }
    const matchRoute = readFileSync(
      path.join(
        WEB_ROOT,
        "src/app/api/designer/designs/[designId]/furniture-objects/[objectId]/matches/route.ts",
      ),
      "utf8",
    );
    assert.equal(matchRoute.includes("isValidRecognizedObjectId"), true);
    assert.equal(matchRoute.includes("validateUuidParams"), true);
  });
});
