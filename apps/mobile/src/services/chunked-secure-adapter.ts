/**
 * Pure chunked Keychain/Keystore storage adapter.
 * Expo SecureStore enforces a ~2048-byte limit per item on iOS/Android, while Supabase
 * sessions commonly exceed 2 KB. Chunking keeps EVERY byte inside hardware-backed
 * encrypted storage with ZERO fallback to unencrypted AsyncStorage and ZERO aes-js dependency.
 */

export const SECURE_CHUNK_SIZE = 1800;

export interface RawSecureKeyValueStore {
  getItemAsync(key: string): Promise<string | null>;
  setItemAsync(key: string, value: string): Promise<void>;
  deleteItemAsync(key: string): Promise<void>;
}

const SAFE_KEY_PATTERN = /[^a-zA-Z0-9._-]/g;

function normalizeBaseKey(key: string): string {
  return key.replace(SAFE_KEY_PATTERN, "_");
}

function manifestKey(base: string): string {
  return `${base}.__chunks`;
}

function chunkKey(base: string, index: number): string {
  return `${base}.__c${index}`;
}

export class ChunkedKeyValueAdapter {
  private readonly store: RawSecureKeyValueStore;
  private readonly chunkSize: number;

  constructor(store: RawSecureKeyValueStore, chunkSize = SECURE_CHUNK_SIZE) {
    this.store = store;
    this.chunkSize = chunkSize;
  }

  async getItem(key: string): Promise<string | null> {
    const base = normalizeBaseKey(key);
    const countRaw = await this.store.getItemAsync(manifestKey(base));
    if (!countRaw) {
      return this.store.getItemAsync(base);
    }
    const count = Number.parseInt(countRaw, 10);
    if (!Number.isFinite(count) || count <= 0 || count > 32) {
      await this.removeItem(key);
      return null;
    }
    const parts: string[] = [];
    for (let i = 0; i < count; i += 1) {
      const part = await this.store.getItemAsync(chunkKey(base, i));
      if (part === null) {
        // Corrupt partial write — fail closed and clear stale manifest.
        await this.removeItem(key);
        return null;
      }
      parts.push(part);
    }
    return parts.join("");
  }

  async setItem(key: string, value: string): Promise<void> {
    const base = normalizeBaseKey(key);
    const prevRaw = await this.store.getItemAsync(manifestKey(base));
    const prevCount = prevRaw ? Number.parseInt(prevRaw, 10) : 0;

    if (value.length <= this.chunkSize) {
      await this.store.setItemAsync(base, value);
      await this.store.deleteItemAsync(manifestKey(base));
      if (Number.isFinite(prevCount) && prevCount > 0) {
        for (let i = 0; i < prevCount; i += 1) {
          await this.store.deleteItemAsync(chunkKey(base, i));
        }
      }
      return;
    }

    const totalChunks = Math.ceil(value.length / this.chunkSize);
    if (totalChunks > 32) {
      throw new Error("Session payload exceeds secure storage safety cap.");
    }
    for (let i = 0; i < totalChunks; i += 1) {
      const slice = value.slice(i * this.chunkSize, (i + 1) * this.chunkSize);
      await this.store.setItemAsync(chunkKey(base, i), slice);
    }
    await this.store.setItemAsync(manifestKey(base), String(totalChunks));
    await this.store.deleteItemAsync(base);

    if (Number.isFinite(prevCount) && prevCount > totalChunks) {
      for (let i = totalChunks; i < prevCount; i += 1) {
        await this.store.deleteItemAsync(chunkKey(base, i));
      }
    }
  }

  async removeItem(key: string): Promise<void> {
    const base = normalizeBaseKey(key);
    const countRaw = await this.store.getItemAsync(manifestKey(base));
    const count = countRaw ? Number.parseInt(countRaw, 10) : 0;
    await this.store.deleteItemAsync(base);
    await this.store.deleteItemAsync(manifestKey(base));
    if (Number.isFinite(count) && count > 0 && count <= 32) {
      for (let i = 0; i < count; i += 1) {
        await this.store.deleteItemAsync(chunkKey(base, i));
      }
    }
  }
}
