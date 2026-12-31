import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { AppErrorBoundary } from "../src/components/error-boundary";
import { MobileAuthProvider } from "../src/providers/mobile-auth-provider";
import { ThemeProvider } from "../src/theme";
import { RUUMIVO_COLORS } from "../src/theme/tokens";

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <ThemeProvider initialPreference="light">
        <MobileAuthProvider>
          <AppErrorBoundary>
            <StatusBar style="dark" />
            <Stack
              screenOptions={{
                headerShown: false,
                contentStyle: { backgroundColor: RUUMIVO_COLORS.background },
              }}
            >
              <Stack.Screen name="index" />
              <Stack.Screen name="onboarding" />
              <Stack.Screen name="(auth)" />
              <Stack.Screen name="(tabs)" />
              <Stack.Screen name="auth/callback" />
            </Stack>
          </AppErrorBoundary>
        </MobileAuthProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}
