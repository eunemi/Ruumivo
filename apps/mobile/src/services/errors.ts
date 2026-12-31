/**
 * Normalized mobile networking error hierarchy.
 * Separates HTTP errors, transport/network failures, and request timeouts.
 */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;

  constructor(params: {
    readonly message: string;
    readonly status: number;
    readonly code: string;
    readonly requestId?: string | null;
  }) {
    super(params.message);
    this.name = "ApiError";
    this.status = params.status;
    this.code = params.code;
    this.requestId = params.requestId ?? null;
  }
}

export class NetworkError extends Error {
  readonly causeMessage: string | null;

  constructor(message = "Unable to reach the Ruumivo server.", causeMessage?: string) {
    super(message);
    this.name = "NetworkError";
    this.causeMessage = causeMessage ?? null;
  }
}

export class RequestTimeoutError extends Error {
  readonly timeoutMs: number;

  constructor(timeoutMs: number, message?: string) {
    super(message ?? `Request timed out after ${timeoutMs}ms.`);
    this.name = "RequestTimeoutError";
    this.timeoutMs = timeoutMs;
  }
}
