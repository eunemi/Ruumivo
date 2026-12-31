import { Redirect, Tabs } from "expo-router";
import { Platform } from "react-native";
import { LoadingView } from "../../src/components/loading-view";
import { MobileBottomTabBar } from "../../src/components/navigation";
import { useProtectedRoute } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

/**
 * Auth-protected primary bottom tab navigation for Ruumivo Mobile.
 * Uses Expo Router history back-behavior for Android hardware back handling,
 * platform-appropriate transitions, safe-area & keyboard-aware custom tab bar,
 * and distinct accessible visual treatment for the centered Design tab.
 *
 * When Supabase environment variables are absent (`unavailable`), tabs still render
 * honestly with unconfigured notices rather than looping or fabricating sessions.
 */
export default function TabsLayout() {
  const { theme } = useTheme();
  const status = useProtectedRoute("/(tabs)");

  if (status === "recovery") {
    return <Redirect href="/(auth)/reset-password" />;
  }

  if (
    status === "loading" ||
    status === "onboarding" ||
    status === "unauthenticated" ||
    status === "session_expired" ||
    status === "email_verification_required"
  ) {
    return <LoadingView message="Verifying secure session..." />;
  }

  return (
    <Tabs
      backBehavior="history"
      tabBar={(props) => <MobileBottomTabBar {...props} />}
      screenOptions={{
        headerShown: false,
        animation: Platform.OS === "ios" ? "shift" : "fade",
        tabBarHideOnKeyboard: true,
        sceneStyle: {
          backgroundColor: theme.colors.background,
        },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: "Home",
          tabBarAccessibilityLabel: "Home",
        }}
      />
      <Tabs.Screen
        name="projects"
        options={{
          title: "Projects",
          tabBarAccessibilityLabel: "Projects",
        }}
      />
      <Tabs.Screen
        name="design"
        options={{
          title: "Design",
          tabBarAccessibilityLabel: "Design Studio",
        }}
      />
      <Tabs.Screen
        name="discover"
        options={{
          title: "Discover",
          tabBarAccessibilityLabel: "Discover",
        }}
      />
      <Tabs.Screen
        name="profile"
        options={{
          title: "Profile",
          tabBarAccessibilityLabel: "Profile",
        }}
      />
    </Tabs>
  );
}
