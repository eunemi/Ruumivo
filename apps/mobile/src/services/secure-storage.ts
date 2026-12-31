import * as SecureStore from "expo-secure-store";
import { ChunkedKeyValueAdapter } from "./chunked-secure-adapter";

const ONBOARDING_COMPLETED_KEY = "ruumivo.onboarding.completed.v1";

/**
 * Hardware-backed encrypted storage backed solely by `expo-secure-store`.
 * Uses chunking for >1800-char Supabase sessions; NEVER falls back to unencrypted storage.
 */
export const SecureSessionStorage = new ChunkedKeyValueAdapter({
  getItemAsync: (key) => SecureStore.getItemAsync(key),
  setItemAsync: (key, value) =>
    SecureStore.setItemAsync(key, value, {
      keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
    }),
  deleteItemAsync: (key) => SecureStore.deleteItemAsync(key),
});

export const OnboardingStorage = {
  async isCompleted(): Promise<boolean> {
    try {
      const value = await SecureStore.getItemAsync(ONBOARDING_COMPLETED_KEY);
      return value === "1";
    } catch {
      return false;
    }
  },
  async markCompleted(): Promise<void> {
    try {
      await SecureStore.setItemAsync(ONBOARDING_COMPLETED_KEY, "1", {
        keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
      });
    } catch {
      // Non-sensitive onboarding preference failure should not block sign-in.
    }
  },
  async reset(): Promise<void> {
    try {
      await SecureStore.deleteItemAsync(ONBOARDING_COMPLETED_KEY);
    } catch {
      // Ignore cleanup error cleanly.
    }
  },
};
