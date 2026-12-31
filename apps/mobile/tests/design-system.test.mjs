import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const MOBILE_ROOT = path.resolve(import.meta.dirname, "..");

const { contrastRatio } = require(path.join(MOBILE_ROOT, ".test-dist/theme/contrast.js"));
const { LIGHT_COLORS } = require(path.join(MOBILE_ROOT, ".test-dist/theme/lightTheme.js"));
const { DARK_COLORS } = require(path.join(MOBILE_ROOT, ".test-dist/theme/darkTheme.js"));
const { SPACING, TOUCH_TARGETS } = require(path.join(MOBILE_ROOT, ".test-dist/theme/spacing.js"));
const { resolveMotionDuration } = require(path.join(MOBILE_ROOT, ".test-dist/theme/motion.js"));

describe("PART 15.2 Mobile Design System Tokens & WCAG Contrast", () => {
  it("satisfies WCAG 2.2 AA contrast across all light and dark semantic pairs", () => {
    for (const [mode, c] of [
      ["light", LIGHT_COLORS],
      ["dark", DARK_COLORS],
    ]) {
      const textPairs = [
        ["foreground/background", c.foreground, c.background, 4.5],
        ["foreground/backgroundSecondary", c.foreground, c.backgroundSecondary, 4.5],
        ["foreground/surface", c.foreground, c.surface, 4.5],
        ["mutedForeground/background", c.mutedForeground, c.background, 4.5],
        ["mutedForeground/backgroundSecondary", c.mutedForeground, c.backgroundSecondary, 4.5],
        ["mutedForeground/surface", c.mutedForeground, c.surface, 4.5],
        ["primaryForeground/primary", c.primaryForeground, c.primary, 4.5],
        ["accentForeground/accent", c.accentForeground, c.accent, 4.5],
        ["disabledForeground/disabledBackground", c.disabledForeground, c.disabledBackground, 4.5],
        ["success/successSurface", c.success, c.successSurface, 4.5],
        ["warning/warningSurface", c.warning, c.warningSurface, 4.5],
        ["error/errorSurface", c.error, c.errorSurface, 4.5],
        ["info/infoSurface", c.info, c.infoSurface, 4.5],
        ["borderStrong/surface (UI)", c.borderStrong, c.surface, 3.0],
      ];
      for (const [label, fg, bg, min] of textPairs) {
        const ratio = contrastRatio(fg, bg);
        assert.ok(
          ratio >= min,
          `${mode} ${label} contrast ${ratio.toFixed(2)}:1 < ${min}:1 (${fg} on ${bg})`,
        );
      }
    }
  });

  it("keeps light and dark semantic key sets identical", () => {
    assert.deepEqual(Object.keys(DARK_COLORS).sort(), Object.keys(LIGHT_COLORS).sort());
  });

  it("enforces 4dp spacing scale, touch target minimums, and reduced motion", () => {
    for (const [k, v] of Object.entries(SPACING)) {
      assert.equal(v % 4, 0, `SPACING.${k}=${v} is not a multiple of 4`);
    }
    assert.ok(TOUCH_TARGETS.iosMin >= 44);
    assert.ok(TOUCH_TARGETS.androidMin >= 48);
    assert.equal(resolveMotionDuration(200, true), 0);
    assert.equal(resolveMotionDuration(200, false), 200);
  });
});

describe("PART 15.2 Reusable Component Library & Dev Showcase Guardrails", () => {
  it("exports all required component groups without browser CSS or forbidden imports", () => {
    const requiredByFile = {
      "src/components/ui/foundation.tsx": [
        "AppText", "AppHeading", "AppView", "AppContainer", "AppScreen",
        "AppDivider", "AppIcon", "AppImage", "AppSurface",
      ],
      "src/components/ui/buttons.tsx": [
        "PrimaryButton", "SecondaryButton", "OutlineButton", "TextButton",
        "IconButton", "FloatingActionButton",
      ],
      "src/components/ui/forms.tsx": [
        "TextInputField", "PasswordInputField", "SearchInput", "TextAreaField",
        "Checkbox", "RadioGroup", "SwitchField", "SelectField",
        "FormErrorMessage", "FormFieldLabel",
      ],
      "src/components/ui/cards.tsx": [
        "AppCard", "ImageCard", "ProductCard", "InteriorStyleCard",
        "RoomCard", "DesignCard", "PriceDisplay", "StatusBadge", "FilterChip",
      ],
      "src/components/ui/feedback.tsx": [
        "LoadingSpinner", "SkeletonLoader", "EmptyState", "ErrorState",
        "OfflineState", "InlineAlert", "ProgressBar", "ToastNotification",
      ],
      "src/components/ui/overlays.tsx": [
        "AppModal", "ConfirmationDialog", "AppBottomSheet",
        "AppHeader", "BackButton", "SectionHeader", "TabBarItem",
      ],
    };

    for (const [rel, names] of Object.entries(requiredByFile)) {
      const src = readFileSync(path.join(MOBILE_ROOT, rel), "utf8");
      for (const name of names) {
        assert.ok(
          src.includes(`export function ${name}`) || src.includes(`export const ${name}`),
          `Missing export ${name} in ${rel}`,
        );
      }
      assert.equal(src.includes("next/"), false, `Unexpected Next.js import in ${rel}`);
      assert.equal(src.includes("localStorage"), false);
      assert.equal(src.includes("dangerouslySetInnerHTML"), false);
    }

    const cards = readFileSync(path.join(MOBILE_ROOT, "src/components/ui/cards.tsx"), "utf8");
    assert.ok(cards.includes("Price unavailable"));
  });

  it("blocks /dev/components in production and keeps it out of production tabs", () => {
    const devRoute = readFileSync(path.join(MOBILE_ROOT, "app/dev/components.tsx"), "utf8");
    assert.ok(devRoute.includes("if (!__DEV__)"));
    assert.ok(devRoute.includes('Redirect href="/(tabs)"'));

    const tabs = readFileSync(path.join(MOBILE_ROOT, "app/(tabs)/_layout.tsx"), "utf8");
    assert.equal(tabs.includes("dev/components"), false);
  });
});
