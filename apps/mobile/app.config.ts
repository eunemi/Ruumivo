import type { ExpoConfig } from "expo/config";

/**
 * Provisional Ruumivo Expo application configuration.
 * Identifiers (`com.ruumivo.app`, scheme `ruumivo`) remain provisional until stakeholder approval.
 * Zero device permissions (camera, microphone, location, photo library, notifications) are
 * requested during startup; add permissions strictly when their features are implemented.
 */
const config: ExpoConfig = {
  name: "Ruumivo",
  slug: "ruumivo",
  version: "0.1.0",
  orientation: "portrait",
  scheme: "ruumivo",
  userInterfaceStyle: "light",
  android: {
    package: "com.ruumivo.app",
    permissions: [],
    blockedPermissions: [
      "android.permission.CAMERA",
      "android.permission.RECORD_AUDIO",
      "android.permission.ACCESS_FINE_LOCATION",
      "android.permission.ACCESS_COARSE_LOCATION",
      "android.permission.POST_NOTIFICATIONS",
    ],
  },
  ios: {
    bundleIdentifier: "com.ruumivo.app",
    supportsTablet: true,
    infoPlist: {
      ITSAppUsesNonExemptEncryption: false,
    },
  },
  plugins: ["expo-router", "expo-status-bar", "expo-secure-store"],
  experiments: {
    typedRoutes: true,
  },
  extra: {
    appEnv: process.env.EXPO_PUBLIC_APP_ENV ?? "development",
    provisionalIdentifiers: true,
  },
};

export default config;
