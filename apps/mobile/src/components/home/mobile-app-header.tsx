import { useState } from "react";
import { Image, Pressable, View } from "react-native";
import { useTheme } from "../../theme";
import { getSafeUserInitials, isSafeImageUrl } from "../../utils/greeting";
import { AppText } from "../ui";
import { PersonalizedGreeting } from "./personalized-greeting";

export interface MobileAppHeaderProps {
  readonly fullName?: string | null;
  readonly email?: string | null;
  readonly avatarUrl?: string | null;
  readonly onProfilePress: () => void;
  readonly referenceDate?: Date;
}

/**
 * Editorial mobile home header: Ruumivo branding, personalized greeting,
 * and profile avatar / initials button.
 * Intentionally omits any notification bell until a functional notification service exists.
 */
export function MobileAppHeader({
  fullName,
  email,
  avatarUrl,
  onProfilePress,
  referenceDate,
}: MobileAppHeaderProps) {
  const { theme, minTouchTarget } = useTheme();
  const [imageFailed, setImageFailed] = useState(false);

  const safeAvatarUrl = !imageFailed ? isSafeImageUrl(avatarUrl) : null;
  const initials = getSafeUserInitials(fullName, email);
  const avatarLabel = fullName?.trim()
    ? `Open profile for ${fullName.trim()}`
    : "Open account profile";

  return (
    <View style={{ gap: theme.spacing.sm }}>
      <View
        style={{
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
          gap: theme.spacing.md,
        }}
      >
        <View style={{ gap: 2 }}>
          <AppText
            variant="label"
            color="primary"
            style={{ letterSpacing: 1.8, textTransform: "uppercase" }}
          >
            Ruumivo
          </AppText>
          <AppText variant="caption" color="mutedForeground">
            Interior Design Studio
          </AppText>
        </View>

        <Pressable
          accessibilityRole="button"
          accessibilityLabel={avatarLabel}
          accessibilityHint="Navigates to your account and preferences tab"
          onPress={onProfilePress}
          style={({ pressed }) => ({
            width: Math.max(minTouchTarget, 44),
            height: Math.max(minTouchTarget, 44),
            borderRadius: theme.radius.pill,
            overflow: "hidden",
            backgroundColor: pressed
              ? theme.colors.primaryPressed
              : theme.colors.primary,
            borderWidth: theme.layout.borderWidth,
            borderColor: theme.colors.borderStrong,
            alignItems: "center",
            justifyContent: "center",
          })}
        >
          {safeAvatarUrl ? (
            <Image
              source={{ uri: safeAvatarUrl }}
              accessibilityLabel={`${fullName ?? "User"} profile avatar`}
              onError={() => setImageFailed(true)}
              style={{ width: "100%", height: "100%" }}
              resizeMode="cover"
            />
          ) : (
            <AppText
              variant="label"
              color="primaryForeground"
              style={{ fontWeight: "700" }}
            >
              {initials}
            </AppText>
          )}
        </Pressable>
      </View>

      <PersonalizedGreeting fullName={fullName} referenceDate={referenceDate} />
      <AppText variant="bodySm" color="mutedForeground">
        Plan rooms, explore interior styles, and review verified furniture pieces.
      </AppText>
    </View>
  );
}
