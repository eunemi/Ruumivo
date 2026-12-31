import { Redirect } from "expo-router";
import { LoadingView } from "../src/components/loading-view";
import { useAuth } from "../src/providers/mobile-auth-provider";

/**
 * Auth-aware entry route preventing protected screen flashes during session restoration.
 */
export default function IndexRoute() {
  const { status } = useAuth();
  if (status === "loading") {
    return <LoadingView message="Restoring secure session..." />;
  }
  if (status === "onboarding") {
    return <Redirect href="/onboarding" />;
  }
  if (status === "recovery") {
    return <Redirect href="/(auth)/reset-password" />;
  }
  if (status === "session_expired") {
    return <Redirect href="/(auth)/session-expired" />;
  }
  if (status === "email_verification_required") {
    return <Redirect href="/(auth)/verify-email" />;
  }
  if (status === "unauthenticated") {
    return <Redirect href="/(auth)/welcome" />;
  }
  return <Redirect href="/(tabs)" />;
}
