import { Tabs } from "expo-router";
import { RUUMIVO_COLORS } from "../../src/theme/tokens";

/**
 * Primary Ruumivo mobile bottom navigation foundation.
 * Each tab currently renders an honest shell screen without simulated data.
 */
export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: RUUMIVO_COLORS.primary,
        tabBarInactiveTintColor: RUUMIVO_COLORS.mutedForeground,
        tabBarStyle: {
          backgroundColor: RUUMIVO_COLORS.surface,
          borderTopColor: RUUMIVO_COLORS.border,
        },
        sceneStyle: {
          backgroundColor: RUUMIVO_COLORS.background,
        },
      }}
    >
      <Tabs.Screen name="index" options={{ title: "Home" }} />
      <Tabs.Screen name="projects" options={{ title: "Projects" }} />
      <Tabs.Screen name="design" options={{ title: "Design" }} />
      <Tabs.Screen name="discover" options={{ title: "Discover" }} />
      <Tabs.Screen name="profile" options={{ title: "Profile" }} />
    </Tabs>
  );
}
