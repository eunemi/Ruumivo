import { parseRetryAfterMs } from "@/lib/designer/validation";
import type {
  DesignComparisonResponse,
  DesignSourceImageUrlResponse,
} from "@/types/comparison";
import type {
  GeneratedDesignDetailResponse,
  GeneratedDesignImageUrlResponse,
  GeneratedDesignListResponse,
  GenerationListResponse,
  GenerationStatusResponse,
  GenerationSubmitPayload,
  GenerationSubmitResponse,
  NormalizedApiError,
  RoomImageUploadResponse,
  RoomImageUrlResponse,
  RoomPatchResponse,
  RoomType,
} from "@/types/designer";

function buildBaseUrl(projectId: string, roomId: string): string {
  return `/api/designer/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}`;
}

function normalizeErrorPayload(
  status: number,
  rawBody: unknown,
  retryAfterHeader: string | null,
): NormalizedApiError {
  const retryAfterMs = parseRetryAfterMs(retryAfterHeader);

  if (rawBody && typeof rawBody === "object") {
    const asRecord = rawBody as Record<string, unknown>;
    const nested = asRecord.error;
    if (nested && typeof nested === "object") {
      const errObj = nested as Record<string, unknown>;
      const code =
        typeof errObj.code === "string" ? errObj.code : `HTTP_${status}`;
      const message =
        typeof errObj.message === "string"
          ? errObj.message
          : "Request could not be completed.";
      const requestId =
        typeof errObj.request_id === "string" ? errObj.request_id : undefined;
      return { status, code, message, requestId, retryAfterMs };
    }
    if (typeof asRecord.error === "string") {
      return {
        status,
        code: status === 401 ? "UNAUTHORIZED" : status === 403 ? "FORBIDDEN" : `HTTP_${status}`,
        message: asRecord.error,
        retryAfterMs,
      };
    }
  }

  return {
    status,
    code:
      status === 401
        ? "UNAUTHORIZED"
        : status === 403
          ? "FORBIDDEN"
          : `HTTP_${status}`,
    message:
      status === 401
        ? "Your session has expired. Please sign in again."
        : "The request could not be completed right now.",
    retryAfterMs,
  };
}

export class DesignerApiClientError extends Error {
  readonly details: NormalizedApiError;

  constructor(details: NormalizedApiError) {
    super(details.message);
    this.name = "DesignerApiClientError";
    this.details = details;
  }
}

async function fetchJson<T>(
  url: string,
  options: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new DesignerApiClientError({
      status: 0,
      code: "NETWORK_ERROR",
      message:
        "Network connection lost while reaching Ruumivo. Verify your connection before retrying.",
      uncertainNetworkOutcome: options.method === "POST",
    });
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const parsed = await response.json().catch(() => null);
  if (!response.ok) {
    const normalized = normalizeErrorPayload(
      response.status,
      parsed,
      response.headers.get("retry-after"),
    );
    throw new DesignerApiClientError({
      ...normalized,
      uncertainNetworkOutcome:
        options.method === "POST" && response.status >= 500 && normalized.code !== "AI_DISABLED",
    });
  }

  if (parsed === null) {
    throw new DesignerApiClientError({
      status: response.status,
      code: "INVALID_RESPONSE",
      message: "Received an unexpected response from the server.",
      uncertainNetworkOutcome: options.method === "POST",
    });
  }

  return parsed as T;
}

export function patchRoomType(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly roomType: RoomType;
  readonly signal?: AbortSignal;
}): Promise<RoomPatchResponse> {
  return fetchJson<RoomPatchResponse>(
    buildBaseUrl(params.projectId, params.roomId),
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ room_type: params.roomType }),
      signal: params.signal,
    },
  );
}

export function getRoomPhotoSignedUrl(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly signal?: AbortSignal;
}): Promise<RoomImageUrlResponse> {
  return fetchJson<RoomImageUrlResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/image`,
    { method: "GET", signal: params.signal },
  );
}

export function deleteRoomPhoto(params: {
  readonly projectId: string;
  readonly roomId: string;
}): Promise<void> {
  return fetchJson<void>(
    `${buildBaseUrl(params.projectId, params.roomId)}/image`,
    { method: "DELETE" },
  );
}

/**
 * Uses XMLHttpRequest so measurable upload progress events can be displayed honestly.
 * Passes `null` when the browser cannot determine total bytes (indeterminate state).
 */
export function uploadRoomPhotoWithProgress(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly file: File;
  readonly onProgress: (percent: number | null) => void;
  readonly signal?: AbortSignal;
}): Promise<RoomImageUploadResponse> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${buildBaseUrl(params.projectId, params.roomId)}/image`);
    xhr.withCredentials = true;

    const handleAbort = () => {
      xhr.abort();
      reject(new DOMException("Upload aborted", "AbortError"));
    };

    if (params.signal) {
      if (params.signal.aborted) {
        handleAbort();
        return;
      }
      params.signal.addEventListener("abort", handleAbort, { once: true });
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        const pct = Math.min(100, Math.round((event.loaded / event.total) * 100));
        params.onProgress(pct);
      } else {
        params.onProgress(null);
      }
    };

    xhr.onload = () => {
      params.signal?.removeEventListener("abort", handleAbort);
      let body: unknown = null;
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        body = null;
      }

      if (xhr.status >= 200 && xhr.status < 300 && body) {
        resolve(body as RoomImageUploadResponse);
        return;
      }

      reject(
        new DesignerApiClientError(
          normalizeErrorPayload(
            xhr.status,
            body,
            xhr.getResponseHeader("retry-after"),
          ),
        ),
      );
    };

    xhr.onerror = () => {
      params.signal?.removeEventListener("abort", handleAbort);
      reject(
        new DesignerApiClientError({
          status: 0,
          code: "NETWORK_ERROR",
          message:
            "Network error while uploading your room photograph. Check your connection and try again.",
        }),
      );
    };

    xhr.onabort = () => {
      params.signal?.removeEventListener("abort", handleAbort);
    };

    const formData = new FormData();
    formData.append("file", params.file);
    xhr.send(formData);
  });
}

export function submitGeneration(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly payload: GenerationSubmitPayload;
  readonly idempotencyKey: string;
  readonly signal?: AbortSignal;
}): Promise<GenerationSubmitResponse> {
  return fetchJson<GenerationSubmitResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/generations`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": params.idempotencyKey,
      },
      body: JSON.stringify(params.payload),
      signal: params.signal,
    },
  );
}

export function getGenerationStatus(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly generationId: string;
  readonly signal?: AbortSignal;
}): Promise<GenerationStatusResponse> {
  return fetchJson<GenerationStatusResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/generations/${encodeURIComponent(params.generationId)}`,
    { method: "GET", signal: params.signal },
  );
}

export function listGenerations(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly page?: number;
  readonly limit?: number;
  readonly signal?: AbortSignal;
}): Promise<GenerationListResponse> {
  const search = new URLSearchParams({
    page: String(params.page ?? 1),
    limit: String(params.limit ?? 10),
    sort_order: "desc",
  });
  return fetchJson<GenerationListResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/generations?${search.toString()}`,
    { method: "GET", signal: params.signal },
  );
}

export function cancelGeneration(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly generationId: string;
  readonly signal?: AbortSignal;
}): Promise<GenerationStatusResponse> {
  return fetchJson<GenerationStatusResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/generations/${encodeURIComponent(params.generationId)}/cancel`,
    { method: "POST", signal: params.signal },
  );
}

export function listRoomDesigns(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly page?: number;
  readonly limit?: number;
  readonly signal?: AbortSignal;
}): Promise<GeneratedDesignListResponse> {
  const search = new URLSearchParams({
    page: String(params.page ?? 1),
    limit: String(params.limit ?? 10),
  });
  return fetchJson<GeneratedDesignListResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/designs?${search.toString()}`,
    { method: "GET", signal: params.signal },
  );
}

export function getDesignDetail(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly designId: string;
  readonly signal?: AbortSignal;
}): Promise<GeneratedDesignDetailResponse> {
  return fetchJson<GeneratedDesignDetailResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/designs/${encodeURIComponent(params.designId)}`,
    { method: "GET", signal: params.signal },
  );
}

export function getDesignImageUrl(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly designId: string;
  readonly signal?: AbortSignal;
}): Promise<GeneratedDesignImageUrlResponse> {
  return fetchJson<GeneratedDesignImageUrlResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/designs/${encodeURIComponent(params.designId)}/image`,
    { method: "GET", signal: params.signal },
  );
}

export function getDesignComparison(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly designId: string;
  readonly signal?: AbortSignal;
}): Promise<DesignComparisonResponse> {
  return fetchJson<DesignComparisonResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/designs/${encodeURIComponent(params.designId)}/comparison`,
    { method: "GET", signal: params.signal },
  );
}

export function getDesignSourceImageUrl(params: {
  readonly projectId: string;
  readonly roomId: string;
  readonly designId: string;
  readonly signal?: AbortSignal;
}): Promise<DesignSourceImageUrlResponse> {
  return fetchJson<DesignSourceImageUrlResponse>(
    `${buildBaseUrl(params.projectId, params.roomId)}/designs/${encodeURIComponent(params.designId)}/source-image`,
    { method: "GET", signal: params.signal },
  );
}
