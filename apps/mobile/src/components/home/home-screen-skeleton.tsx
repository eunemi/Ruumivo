import { View } from "react-native";
import { useTheme } from "../../theme";
import { AppCard, SkeletonLoader } from "../ui";

/**
 * Accessible reduced-motion-aware loading skeleton matching Home Screen section layout.
 */
export function HomeScreenSkeleton() {
  const { theme } = useTheme();
  return (
    <View
      accessibilityLabel="Loading home dashboard"
      style={{ gap: theme.spacing.lg }}
    >
      <View style={{ gap: theme.spacing.xs }}>
        <SkeletonLoader height={16} width="45%" />
        <SkeletonLoader height={28} width="70%" />
      </View>

      <AppCard style={{ gap: theme.spacing.md }}>
        <SkeletonLoader height={20} width="65%" />
        <SkeletonLoader height={14} width="95%" />
        <SkeletonLoader height={44} width="100%" />
      </AppCard>

      <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", rowGap: theme.spacing.sm }}>
        {[1, 2, 3, 4].map((idx) => (
          <View key={idx} style={{ width: "48%" }}>
            <SkeletonLoader height={64} width="100%" />
          </View>
        ))}
      </View>

      <AppCard style={{ gap: theme.spacing.sm }}>
        <SkeletonLoader height={18} width="50%" />
        <SkeletonLoader height={88} width="100%" />
      </AppCard>
    </View>
  );
}
