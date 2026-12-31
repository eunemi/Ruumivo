import { View } from "react-native";
import { useTheme } from "../../theme";
import { isSafeImageUrl } from "../../utils/greeting";
import { AppHeading, AppImage, AppSurface, AppText, OutlineButton, PrimaryButton } from "../ui";

export interface FeaturedDesignCardProps {
  readonly imageUri?: string | null;
  readonly onDesignPress: () => void;
  readonly onExploreStylesPress: () => void;
}

/**
 * Editorial hero card on the authenticated Home Screen.
 * Does NOT fabricate AI-generated room transformations as user results;
 * uses clean brand editorial framing unless an approved asset URI is explicitly passed.
 */
export function FeaturedDesignCard({
  imageUri,
  onDesignPress,
  onExploreStylesPress,
}: FeaturedDesignCardProps) {
  const { theme } = useTheme();
  const safeUri = isSafeImageUrl(imageUri);

  return (
    <AppSurface
      padded={false}
      shadow="subtle"
      style={{
        overflow: "hidden",
        borderColor: theme.colors.borderStrong,
        backgroundColor: theme.colors.backgroundSecondary,
      }}
    >
      {safeUri ? (
        <AppImage
          uri={safeUri}
          alt="Curated interior design inspiration"
          aspectRatio={16 / 9}
        />
      ) : (
        <View
          accessibilityRole="none"
          style={{
            height: 88,
            backgroundColor: theme.colors.primary,
            paddingHorizontal: theme.spacing.lg,
            paddingVertical: theme.spacing.md,
            justifyContent: "flex-end",
          }}
        >
          <View
            style={{
              width: 44,
              height: 4,
              borderRadius: theme.radius.pill,
              backgroundColor: theme.colors.accent,
              marginBottom: theme.spacing.xs,
            }}
          />
          <AppText
            variant="caption"
            color="primaryForeground"
            style={{ letterSpacing: 1.4, textTransform: "uppercase", fontWeight: "700" }}
          >
            Editorial Studio
          </AppText>
        </View>
      )}

      <View style={{ padding: theme.spacing.lg, gap: theme.spacing.md }}>
        <View style={{ gap: theme.spacing.xs }}>
          <AppHeading level={2}>Reimagine Your Space</AppHeading>
          <AppText variant="body" color="mutedForeground">
            Transform your room with personalized AI-powered interior design.
          </AppText>
        </View>

        <View style={{ gap: theme.spacing.sm }}>
          <PrimaryButton
            label="Design My Room"
            leftIcon="design"
            fullWidth
            onPress={onDesignPress}
            accessibilityHint="Opens the Design Studio tab without automatically generating an image"
          />
          <OutlineButton
            label="Explore Interior Styles"
            fullWidth
            onPress={onExploreStylesPress}
            accessibilityHint="Opens interior style discovery in the Discover tab"
          />
        </View>
      </View>
    </AppSurface>
  );
}
