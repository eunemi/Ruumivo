/**
 * Safe development-only mobile logger.
 * Strips sensitive keys, bearer tokens, signed URLs, and query parameters before logging.
 */

const SENSITIVE_KEY_PATTERN =
  /(authorization|token|secret|password|apikey|api[_-]?key|cookie|signed[_-]?url|photo|image[_-]?bytes)/i;

function sanitizeValue(value: unknown, depth = 0): unknown {
  if (depth > 3) {
    return "[Truncated]";
  }
  if (typeof value === "string") {
    // Drop URL query strings so signed tokens never reach console logs.
    if (/^https?:\/\//i.test(value)) {
      const qIdx = value.indexOf("?");
      return qIdx >= 0 ? `${value.slice(0, qIdx)}?[REDACTED]` : value;
    }
    if (/^Bearer\s+/i.test(value)) {
      return "Bearer [REDACTED]";
    }
    return value.length > 240 ? `${value.slice(0, 240)}...` : value;
  }
  if (Array.isArray(value)) {
    return value.slice(0, 10).map((item) => sanitizeValue(item, depth + 1));
  }
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) {
      out[k] = SENSITIVE_KEY_PATTERN.test(k) ? "[REDACTED]" : sanitizeValue(v, depth + 1);
    }
    return out;
  }
  return value;
}

export class MobileLogger {
  private readonly enabled: boolean;

  constructor(enabled: boolean) {
    this.enabled = enabled;
  }

  debug(message: string, meta?: Record<string, unknown>): void {
    if (!this.enabled) return;
    if (meta) {
      console.debug(`[Ruumivo] ${message}`, sanitizeValue(meta));
      return;
    }
    console.debug(`[Ruumivo] ${message}`);
  }

  info(message: string, meta?: Record<string, unknown>): void {
    if (!this.enabled) return;
    if (meta) {
      console.info(`[Ruumivo] ${message}`, sanitizeValue(meta));
      return;
    }
    console.info(`[Ruumivo] ${message}`);
  }

  warn(message: string, meta?: Record<string, unknown>): void {
    if (!this.enabled) return;
    if (meta) {
      console.warn(`[Ruumivo] ${message}`, sanitizeValue(meta));
      return;
    }
    console.warn(`[Ruumivo] ${message}`);
  }

  error(message: string, meta?: Record<string, unknown>): void {
    if (!this.enabled) return;
    if (meta) {
      console.error(`[Ruumivo] ${message}`, sanitizeValue(meta));
      return;
    }
    console.error(`[Ruumivo] ${message}`);
  }
}

export { sanitizeValue as sanitizeLogValue };
