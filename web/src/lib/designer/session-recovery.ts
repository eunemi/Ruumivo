import { isValidUuid } from "@/lib/designer/validation";

/**
 * Stores ONLY the non-sensitive active generation UUID in sessionStorage for refresh recovery.
 * Never stores access tokens, signed URLs, private photos, or design prompts.
 */
function buildStorageKey(projectId: string, roomId: string): string {
  return `ruumivo.designer.activeGen.${projectId}.${roomId}`;
}

export function readStoredActiveGenerationId(
  projectId: string,
  roomId: string,
): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.sessionStorage.getItem(buildStorageKey(projectId, roomId));
    return isValidUuid(raw) ? raw : null;
  } catch {
    return null;
  }
}

export function writeStoredActiveGenerationId(
  projectId: string,
  roomId: string,
  generationId: string | null,
): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    const key = buildStorageKey(projectId, roomId);
    if (generationId && isValidUuid(generationId)) {
      window.sessionStorage.setItem(key, generationId);
    } else {
      window.sessionStorage.removeItem(key);
    }
  } catch {
    // Ignore storage quota or private-browsing exceptions cleanly.
  }
}
