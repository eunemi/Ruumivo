import { Stack } from "expo-router";
import { RUUMIVO_COLORS } from "../../src/theme/tokens";

export default function AuthLayout() {
  return (
    <Stack
      screenOptions={{
        headerShown: false,
        contentStyle: { backgroundColor: RUUMIVO_COLORS.background },
      }}
    />
  );
}
