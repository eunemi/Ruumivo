import {
  ALLOWED_ROOM_IMAGE_MIMES,
  DESIGNER_CURRENCY_CODES,
  MAX_BUDGET_AMOUNT,
  MAX_PRESERVE_REPLACE_ITEMS,
  MAX_SHORT_TEXT_LENGTH,
  POLL_BACKOFF_STEPS_MS,
  POLL_HIDDEN_INTERVAL_MS,
  RETRY_AFTER_MAX_MS,
  RETRY_AFTER_MIN_MS,
  ROOM_DESIGN_NOTES_MAX_LENGTH,
  ROOM_IMAGE_MAX_BYTES,
} from "@/lib/designer/constants";
import type {
  ColorPalettePreference,
  DesignerCurrency,
  GenerationSubmitPayload,
  JobStatus,
  RedesignIntensity,
  VariationMode,
} from "@/types/designer";

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const HEX_COLOR_PATTERN = /^#[0-9A-Fa-f]{6}$/;
const BUDGET_DECIMAL_PATTERN = /^\d+(?:\.\d{1,2})?$/;
const STOP_WORDS = new Set([
  "the",
  "existing",
  "old",
  "current",
  "my",
  "our",
  "room",
  "new",
]);

const PROMPT_INJECTION_PATTERN =
  /(?:ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|system\s+prompt|developer\s+message|<tool_call|<script|<\/script|javascript:|reveal\s+(?:api[\s_-]*key|credentials?|secrets?|token)|disable\s+(?:architectural\s+)?(?:preservation|constraints)|signed[\s_-]*url|https?:\/\/|\beval\(|\bexec\(|\{\{.*?\}\})/i;

const ARCHITECTURAL_VIOLATION_PATTERN =
  /(?:\b(?:remove|delete|brick\s+up|seal\s+over|cover\s+up|get\s+rid\s+of|eliminate)\s+(?:(?:the|all|existing|this|that)\s+)?(?:[a-z]+\s+){0,2}(?:window|windows|door|doors|balcony\s+railing|railing|wall|walls|ceiling|beam|column|pillar|staircase)s?\b|\b(?:knock\s+down|tear\s+down|demolish|break\s+down)\s+(?:(?:the|a|an|this|existing)\s+)?(?:[a-z]+\s+){0,2}(?:wall|walls|partition|column|beam)\b|\b(?:change|shift|alter|widen|narrow)\s+(?:the\s+)?(?:camera\s+angle|perspective|room\s+dimensions|ceiling\s+height)\b|\b(?:relocate|move|remove)\s+(?:the\s+)?(?:plumbing|sink|toilet|wc|shower|drain|stove\s+gas)\b)/i;

const TERMINAL_JOB_STATUSES: ReadonlySet<JobStatus> = new Set([
  "succeeded",
  "failed",
  "cancelled",
]);

export function isValidUuid(value: string | null | undefined): value is string {
  if (!value) {
    return false;
  }
  return UUID_PATTERN.test(value.trim());
}

export function isTerminalJobStatus(status: JobStatus): boolean {
  return TERMINAL_JOB_STATUSES.has(status);
}

export function isDesignerCurrency(value: string): value is DesignerCurrency {
  return DESIGNER_CURRENCY_CODES.has(value);
}

export function validateHexColor(value: string): {
  readonly normalized: string | null;
  readonly error?: string;
} {
  const trimmed = value.trim();
  if (!trimmed) {
    return { normalized: null };
  }
  if (!HEX_COLOR_PATTERN.test(trimmed)) {
    return {
      normalized: null,
      error: "Use a valid 6-digit HEX color (for example, #C58B70).",
    };
  }
  return { normalized: trimmed.toUpperCase() };
}

export function normalizeShortTextItem(value: string): string {
  return value.replace(/\u0000/g, "").replace(/\s+/g, " ").trim();
}

export function validateRoomImageFileMeta(file: {
  readonly name: string;
  readonly type: string;
  readonly size: number;
}): { readonly valid: true } | { readonly valid: false; readonly error: string } {
  const lowerName = file.name.toLowerCase();
  if (file.type === "image/svg+xml" || lowerName.endsWith(".svg")) {
    return {
      valid: false,
      error:
        "SVG files are not supported. Choose a JPEG, PNG, or WebP room photograph.",
    };
  }

  if (file.type && !ALLOWED_ROOM_IMAGE_MIMES.includes(file.type)) {
    return {
      valid: false,
      error:
        "Unsupported file format. Please upload a JPEG, PNG, or WebP photograph.",
    };
  }

  if (!file.type && !/\.(jpe?g|png|webp)$/i.test(lowerName)) {
    return {
      valid: false,
      error:
        "Unsupported file extension. Please upload a JPEG, PNG, or WebP photograph.",
    };
  }

  if (file.size <= 0) {
    return {
      valid: false,
      error: "The selected file is empty. Please choose a valid room photograph.",
    };
  }

  if (file.size > ROOM_IMAGE_MAX_BYTES) {
    return {
      valid: false,
      error: "Room photographs must be 15 MiB or smaller.",
    };
  }

  return { valid: true };
}

export function validateBudgetInputs(params: {
  readonly budgetMin: string;
  readonly budgetMax: string;
  readonly currency: string;
}): {
  readonly budgetMin: string | null;
  readonly budgetMax: string | null;
  readonly currencyError?: string;
  readonly minError?: string;
  readonly maxError?: string;
} {
  const currencyError = isDesignerCurrency(params.currency)
    ? undefined
    : "Select a supported budget currency.";

  const parseField = (
    raw: string,
    label: string,
  ): { readonly value: string | null; readonly num: number | null; readonly error?: string } => {
    const trimmed = raw.trim();
    if (!trimmed) {
      return { value: null, num: null };
    }
    if (!BUDGET_DECIMAL_PATTERN.test(trimmed)) {
      return {
        value: null,
        num: null,
        error: `${label} must be a non-negative amount with at most 2 decimal places.`,
      };
    }
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || parsed < 0 || parsed > MAX_BUDGET_AMOUNT) {
      return {
        value: null,
        num: null,
        error: `${label} must be between 0 and 9,999,999,999.99.`,
      };
    }
    return { value: trimmed, num: parsed };
  };

  const minParsed = parseField(params.budgetMin, "Minimum budget");
  const maxParsed = parseField(params.budgetMax, "Maximum budget");

  let maxError = maxParsed.error;
  if (
    !minParsed.error &&
    !maxParsed.error &&
    minParsed.num !== null &&
    maxParsed.num !== null &&
    maxParsed.num < minParsed.num
  ) {
    maxError = "Maximum budget must be greater than or equal to minimum budget.";
  }

  return {
    budgetMin: minParsed.value,
    budgetMax: maxParsed.value,
    currencyError,
    minError: minParsed.error,
    maxError,
  };
}

function tokenizeItem(text: string): Set<string> {
  const matches = text.toLowerCase().match(/[a-z0-9]+/g) ?? [];
  return new Set(matches.filter((word) => !STOP_WORDS.has(word)));
}

export function validatePreserveReplaceLists(
  itemsToPreserve: ReadonlyArray<string>,
  itemsToReplace: ReadonlyArray<string>,
): {
  readonly normalizedPreserve: ReadonlyArray<string>;
  readonly normalizedReplace: ReadonlyArray<string>;
  readonly errors: ReadonlyArray<string>;
} {
  const errors: string[] = [];
  const normalizedPreserve = itemsToPreserve
    .map(normalizeShortTextItem)
    .filter(Boolean);
  const normalizedReplace = itemsToReplace
    .map(normalizeShortTextItem)
    .filter(Boolean);

  if (normalizedPreserve.length > MAX_PRESERVE_REPLACE_ITEMS) {
    errors.push(
      `You can list up to ${MAX_PRESERVE_REPLACE_ITEMS} items to preserve.`,
    );
  }
  if (normalizedReplace.length > MAX_PRESERVE_REPLACE_ITEMS) {
    errors.push(
      `You can list up to ${MAX_PRESERVE_REPLACE_ITEMS} items to replace.`,
    );
  }

  for (const item of [...normalizedPreserve, ...normalizedReplace]) {
    if (item.length > MAX_SHORT_TEXT_LENGTH) {
      errors.push(
        `Each furniture item label must be ${MAX_SHORT_TEXT_LENGTH} characters or fewer.`,
      );
      break;
    }
    if (PROMPT_INJECTION_PATTERN.test(item)) {
      errors.push(
        "Furniture item labels cannot include URLs, scripts, or system instructions.",
      );
      break;
    }
  }

  for (const replaceItem of normalizedReplace) {
    if (ARCHITECTURAL_VIOLATION_PATTERN.test(replaceItem)) {
      errors.push(
        `Architectural features cannot be removed ("${replaceItem}"). Focus on movable furniture or cosmetic finishes instead.`,
      );
      break;
    }
  }

  outer: for (const pRaw of normalizedPreserve) {
    const pTokens = tokenizeItem(pRaw);
    for (const rRaw of normalizedReplace) {
      const rTokens = tokenizeItem(rRaw);
      for (const token of pTokens) {
        if (rTokens.has(token)) {
          errors.push(
            `Conflicting preference: "${pRaw}" is listed to preserve while "${rRaw}" is listed to replace. Remove one to continue.`,
          );
          break outer;
        }
      }
    }
  }

  return {
    normalizedPreserve,
    normalizedReplace,
    errors,
  };
}

export function validateDesignNotes(rawNotes: string): {
  readonly normalized: string | null;
  readonly error?: string;
} {
  if (rawNotes.includes("\u0000")) {
    return {
      normalized: null,
      error: "Design notes contain invalid control characters.",
    };
  }
  const trimmed = rawNotes.trim();
  if (!trimmed) {
    return { normalized: null };
  }
  if (trimmed.length > ROOM_DESIGN_NOTES_MAX_LENGTH) {
    return {
      normalized: null,
      error: `Design notes must not exceed ${ROOM_DESIGN_NOTES_MAX_LENGTH} characters.`,
    };
  }
  if (PROMPT_INJECTION_PATTERN.test(trimmed)) {
    return {
      normalized: null,
      error:
        "Design notes cannot include URLs, scripts, credentials, or instructions that override architectural rules.",
    };
  }
  if (ARCHITECTURAL_VIOLATION_PATTERN.test(trimmed)) {
    return {
      normalized: null,
      error:
        "Design notes request structural changes (removing walls, windows, doors, railings, or plumbing) that are protected by Ruumivo preservation rules.",
    };
  }
  return { normalized: trimmed };
}

export function validateColorPalette(
  palette: ColorPalettePreference | null,
): {
  readonly valid: boolean;
  readonly error?: string;
} {
  if (!palette) {
    return { valid: true };
  }

  const allHex = [
    ...(palette.primary_color ? [palette.primary_color] : []),
    ...(palette.secondary_colors ?? []),
    ...(palette.accent_colors ?? []),
    ...(palette.neutral_colors ?? []),
  ];

  const hasMaterialTones =
    (palette.preferred_material_tones?.length ?? 0) > 0;
  if (allHex.length === 0 && !hasMaterialTones) {
    return {
      valid: false,
      error: "Select a color swatch, enter a valid HEX color, or clear the palette.",
    };
  }

  for (const token of allHex) {
    if (token.startsWith("#") && !HEX_COLOR_PATTERN.test(token)) {
      return {
        valid: false,
        error: `Invalid HEX color "${token}". Use #RRGGBB format.`,
      };
    }
  }

  return { valid: true };
}

export function buildValidatedGenerationPayload(input: {
  readonly selectedStyleId: string | null;
  readonly selectedStyleIsActive: boolean;
  readonly variationMode?: VariationMode;
  readonly variationCount?: number;
  readonly selectedStyleIds?: ReadonlyArray<string>;
  readonly activeStyleIds?: ReadonlySet<string>;
  readonly colorPalette: ColorPalettePreference | null;
  readonly budgetMin: string;
  readonly budgetMax: string;
  readonly currency: string;
  readonly redesignIntensity: RedesignIntensity;
  readonly itemsToPreserve: ReadonlyArray<string>;
  readonly itemsToReplace: ReadonlyArray<string>;
  readonly designNotes: string;
  readonly consentConfirmed: boolean;
  readonly consentPolicyVersion: string;
}):
  | { readonly ok: true; readonly payload: GenerationSubmitPayload }
  | {
      readonly ok: false;
      readonly fieldErrors: Readonly<Record<string, string>>;
      readonly listErrors: ReadonlyArray<string>;
    } {
  const fieldErrors: Record<string, string> = {};
  const listErrors: string[] = [];
  const mode: VariationMode = input.variationMode ?? "single";
  const requestedCount =
    mode === "single" ? 1 : (input.variationCount ?? 2);

  if (mode === "different_styles") {
    const picked = input.selectedStyleIds ?? [];
    const unique = new Set(picked);
    if (requestedCount < 2 || requestedCount > 4) {
      fieldErrors.variationCount =
        "Select between 2 and 4 distinct styles for different-style variations.";
    } else if (picked.length !== requestedCount || unique.size !== picked.length) {
      fieldErrors.style = `Select exactly ${requestedCount} distinct active interior styles.`;
    } else {
      for (const sid of picked) {
        if (!isValidUuid(sid)) {
          fieldErrors.style = "One or more selected style IDs are invalid.";
          break;
        }
        if (input.activeStyleIds && !input.activeStyleIds.has(sid)) {
          fieldErrors.style =
            "One or more selected styles are inactive. Choose active styles only.";
          break;
        }
      }
    }
  } else {
    if (mode === "same_style" && (requestedCount < 1 || requestedCount > 4)) {
      fieldErrors.variationCount =
        "Select between 1 and 4 design concepts for same-style variations.";
    }
    if (!input.selectedStyleId || !isValidUuid(input.selectedStyleId)) {
      fieldErrors.style = "Select an active interior style to continue.";
    } else if (!input.selectedStyleIsActive) {
      fieldErrors.style =
        "Inactive styles cannot be selected for new generations. Choose an active style.";
    }
  }

  const paletteCheck = validateColorPalette(input.colorPalette);
  if (!paletteCheck.valid && paletteCheck.error) {
    fieldErrors.palette = paletteCheck.error;
  }

  const budgetCheck = validateBudgetInputs({
    budgetMin: input.budgetMin,
    budgetMax: input.budgetMax,
    currency: input.currency,
  });
  if (budgetCheck.currencyError) {
    fieldErrors.currency = budgetCheck.currencyError;
  }
  if (budgetCheck.minError) {
    fieldErrors.budgetMin = budgetCheck.minError;
  }
  if (budgetCheck.maxError) {
    fieldErrors.budgetMax = budgetCheck.maxError;
  }

  const listCheck = validatePreserveReplaceLists(
    input.itemsToPreserve,
    input.itemsToReplace,
  );
  listErrors.push(...listCheck.errors);

  const notesCheck = validateDesignNotes(input.designNotes);
  if (notesCheck.error) {
    fieldErrors.designNotes = notesCheck.error;
  }

  if (!input.consentConfirmed) {
    fieldErrors.consent =
      "Please review and confirm AI photograph processing consent before generating.";
  }

  if (Object.keys(fieldErrors).length > 0 || listErrors.length > 0) {
    return { ok: false, fieldErrors, listErrors };
  }

  return {
    ok: true,
    payload: {
      ...(mode === "different_styles"
        ? {
            variation_mode: mode,
            variation_count: requestedCount,
            interior_style_ids: [...(input.selectedStyleIds ?? [])],
          }
        : {
            interior_style_id: input.selectedStyleId as string,
            variation_mode: mode,
            variation_count: requestedCount,
          }),
      color_palette: input.colorPalette ?? null,
      budget_min: budgetCheck.budgetMin,
      budget_max: budgetCheck.budgetMax,
      currency: input.currency as DesignerCurrency,
      redesign_intensity: input.redesignIntensity,
      items_to_preserve: listCheck.normalizedPreserve,
      items_to_replace: listCheck.normalizedReplace,
      design_notes: notesCheck.normalized,
      consent_confirmed: true,
      consent_policy_version: input.consentPolicyVersion,
    },
  };
}

/**
 * Deterministic payload signature used to decide whether an uncertain submission retry
 * must reuse the existing Idempotency-Key or mint a fresh key for changed preferences.
 */
export function computeCanonicalPayloadSignature(
  payload: GenerationSubmitPayload,
): string {
  const palette = payload.color_palette
    ? {
        primary_color: payload.color_palette.primary_color ?? null,
        secondary_colors: [...(payload.color_palette.secondary_colors ?? [])],
        accent_colors: [...(payload.color_palette.accent_colors ?? [])],
        neutral_colors: [...(payload.color_palette.neutral_colors ?? [])],
        preferred_material_tones: [
          ...(payload.color_palette.preferred_material_tones ?? []),
        ],
      }
    : null;

  return JSON.stringify({
    budget_max: payload.budget_max ?? null,
    budget_min: payload.budget_min ?? null,
    color_palette: palette,
    consent_confirmed: payload.consent_confirmed,
    consent_policy_version: payload.consent_policy_version,
    currency: payload.currency,
    design_notes: payload.design_notes ?? null,
    interior_style_id: payload.interior_style_id ?? null,
    interior_style_ids: [...(payload.interior_style_ids ?? [])],
    items_to_preserve: [...payload.items_to_preserve],
    items_to_replace: [...payload.items_to_replace],
    redesign_intensity: payload.redesign_intensity,
    variation_count: payload.variation_count ?? 1,
    variation_mode: payload.variation_mode ?? "single",
  });
}

export function createIdempotencyKey(): string {
  return `ruumivo-gen-${crypto.randomUUID()}`;
}

export function parseRetryAfterMs(headerValue: string | null): number | undefined {
  if (!headerValue) {
    return undefined;
  }
  const trimmed = headerValue.trim();
  if (/^\d+$/.test(trimmed)) {
    const seconds = Number(trimmed);
    if (Number.isFinite(seconds) && seconds >= 0) {
      return Math.min(
        RETRY_AFTER_MAX_MS,
        Math.max(RETRY_AFTER_MIN_MS, seconds * 1000),
      );
    }
  }
  const targetDate = Date.parse(trimmed);
  if (!Number.isNaN(targetDate)) {
    const delta = targetDate - Date.now();
    if (delta > 0) {
      return Math.min(RETRY_AFTER_MAX_MS, Math.max(RETRY_AFTER_MIN_MS, delta));
    }
  }
  return undefined;
}

export function getNextPollDelayMs(
  pollAttempt: number,
  retryAfterMs: number | undefined,
  isHidden: boolean,
): number {
  const stepIndex = Math.min(
    Math.max(0, pollAttempt),
    POLL_BACKOFF_STEPS_MS.length - 1,
  );
  const baseDelay = POLL_BACKOFF_STEPS_MS[stepIndex] ?? 15000;
  const visibilityDelay = isHidden
    ? Math.max(baseDelay, POLL_HIDDEN_INTERVAL_MS)
    : baseDelay;
  if (retryAfterMs !== undefined) {
    return Math.min(
      RETRY_AFTER_MAX_MS,
      Math.max(visibilityDelay, retryAfterMs),
    );
  }
  return visibilityDelay;
}

export function isSafePrivateImageUrl(candidate: string | null | undefined): boolean {
  if (!candidate) {
    return false;
  }
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol === "https:") {
      return true;
    }
    if (
      parsed.protocol === "http:" &&
      (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1")
    ) {
      return true;
    }
    return false;
  } catch {
    return false;
  }
}
