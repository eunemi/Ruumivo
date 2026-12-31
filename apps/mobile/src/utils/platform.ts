/**
 * Platform-specific networking guidance for local development.
 * Never assumes `localhost` inside a mobile device points to the development computer.
 */

export function describeLocalApiHostGuidance(platformOs: string): string {
  if (platformOs === "android") {
    return "Android emulator uses http://10.0.2.2:8000 (not localhost). Physical Android devices must use your computer's LAN IP or an HTTPS tunnel.";
  }
  if (platformOs === "ios") {
    return "iOS simulator may use http://127.0.0.1:8000. Physical iOS devices must use your computer's LAN IP or an HTTPS tunnel.";
  }
  return "Set EXPO_PUBLIC_API_BASE_URL to your reachable FastAPI origin (HTTPS required in production).";
}
