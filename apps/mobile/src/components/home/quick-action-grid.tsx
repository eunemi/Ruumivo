import { Pressable, View, useWindowDimensions } from "react-native";
import { HOME_QUICK_ACTIONS, type QuickActionDefinition } from "../../config/navigation";
import { useTheme } from "../../theme";
import { AppIcon, AppText, StatusBadge } from "../ui";

export interface QuickActionGridProps {
  readonly actions?: ReadonlyArray<QuickActionDefinition>;
  readonly onPressAction: (action: QuickActionDefinition) => void;
}

/**
 * Compact accessible quick-action grid.
 * Unavailable upcoming modules remain visibly disabled with honest `Soon` badges.
 */
export function QuickActionGrid({
  actions = HOME_QUICK_ACTIONS,
  onPressAction,
}: QuickActionGridProps) {
  const { theme, minTouchTarget } = useTheme();
  const { width } = useWindowDimensions();
  const columns = width >= 600 ? 3 : 2;
  const itemWidth: `${number}%` = columns === 3 ? "31.5%" : "48%";

  return (
    <View
      style={{
        flexDirection: "row",
        flexWrap: "wrap",
        justifyContent: "space-between",
        rowGap: theme.spacing.sm,
      }}
    >
      {actions.map((action) => {
        const disabled = !action.available;
        return (
          <Pressable
            key={action.id}
            accessibilityRole="button"
            accessibilityLabel={
              disabled && action.statusLabel
                ? `${action.label}, ${action.statusLabel}`
                : action.label
            }
            accessibilityHint={action.accessibilityHint}
            accessibilityState={{ disabled }}
            disabled={disabled}
            onPress={disabled ? undefined : () => onPressAction(action)}
            style={({ pressed }) => ({
              width: itemWidth,
              minHeight: Math.max(minTouchTarget + 24, 72),
              padding: theme.spacing.md,
              borderRadius: theme.radius.md,
              borderWidth: theme.layout.borderWidth,
              borderColor: disabled
                ? theme.colors.border
                : theme.colors.borderStrong,
              backgroundColor: disabled
                ? theme.colors.backgroundSecondary
                : pressed
                  ? theme.colors.secondaryPressed
                  : theme.colors.surface,
              justifyContent: "space-between",
              gap: theme.spacing.xs,
            })}
          >
            <View
              style={{
                flexDirection: "row",
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <AppIcon
                name={action.icon}
                size="md"
                color={disabled ? "disabledForeground" : "primary"}
              />
              {disabled && action.statusLabel ? (
                <StatusBadge label={action.statusLabel} tone="neutral" />
              ) : null}
            </View>
            <AppText
              variant="label"
              color={disabled ? "disabledForeground" : "foreground"}
              numberOfLines={2}
            >
              {action.label}
            </AppText>
          </Pressable>
        );
      })}
    </View>
  );
}
