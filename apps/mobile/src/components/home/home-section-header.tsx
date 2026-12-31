import { View } from "react-native";
import { useTheme } from "../../theme";
import { AppHeading, AppText, TextButton } from "../ui";

export interface HomeSectionHeaderProps {
  readonly title: string;
  readonly subtitle?: string;
  readonly actionLabel?: string;
  readonly onAction?: () => void;
}

export function HomeSectionHeader({
  title,
  subtitle,
  actionLabel,
  onAction,
}: HomeSectionHeaderProps) {
  const { theme } = useTheme();
  return (
    <View
      style={{
        flexDirection: "row",
        alignItems: "flex-end",
        justifyContent: "space-between",
        gap: theme.spacing.sm,
      }}
    >
      <View style={{ flex: 1, gap: 2 }}>
        <AppHeading level={2}>{title}</AppHeading>
        {subtitle ? (
          <AppText variant="bodySm" color="mutedForeground">
            {subtitle}
          </AppText>
        ) : null}
      </View>
      {actionLabel && onAction ? (
        <TextButton
          label={actionLabel}
          size="sm"
          onPress={onAction}
          accessibilityLabel={`${actionLabel} for ${title}`}
        />
      ) : null}
    </View>
  );
}
