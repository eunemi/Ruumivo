import {
  ActivityIndicator,
  Pressable,
  View,
  type StyleProp,
  type ViewStyle,
} from "react-native";
import { useTheme } from "../../theme/useTheme";
import { AppIcon, AppText, type AppIconName, type TextColorKey } from "./foundation";

export type ButtonSize = "sm" | "md" | "lg";

export interface BaseButtonProps {
  readonly label: string;
  readonly onPress?: () => void;
  readonly size?: ButtonSize;
  readonly disabled?: boolean;
  readonly loading?: boolean;
  readonly fullWidth?: boolean;
  readonly leftIcon?: AppIconName;
  readonly accessibilityLabel?: string;
  readonly accessibilityHint?: string;
  readonly style?: StyleProp<ViewStyle>;
}

interface ButtonBaseInternalProps extends BaseButtonProps {
  readonly variant: "primary" | "secondary" | "outline" | "text";
}

function ButtonBase({
  variant,
  label,
  onPress,
  size = "md",
  disabled = false,
  loading = false,
  fullWidth = false,
  leftIcon,
  accessibilityLabel,
  accessibilityHint,
  style,
}: ButtonBaseInternalProps) {
  const { theme, minTouchTarget } = useTheme();
  const blocked = disabled || loading;

  const height =
    size === "sm"
      ? minTouchTarget
      : size === "lg"
        ? Math.max(minTouchTarget, 52)
        : Math.max(minTouchTarget, 48);

  const paddingHorizontal =
    variant === "text"
      ? theme.spacing.sm
      : size === "sm"
        ? theme.spacing.md
        : size === "lg"
          ? theme.spacing.xl
          : theme.spacing.lg;

  const resolveColors = (pressed: boolean): {
    readonly bg: string;
    readonly border: string;
    readonly fg: TextColorKey;
  } => {
    if (blocked) {
      return variant === "text"
        ? { bg: "transparent", border: "transparent", fg: "disabledForeground" }
        : {
            bg: theme.colors.disabledBackground,
            border: theme.colors.border,
            fg: "disabledForeground",
          };
    }
    if (variant === "primary") {
      return {
        bg: pressed ? theme.colors.primaryPressed : theme.colors.primary,
        border: theme.colors.primary,
        fg: "primaryForeground",
      };
    }
    if (variant === "secondary") {
      return {
        bg: pressed ? theme.colors.secondaryPressed : theme.colors.secondary,
        border: theme.colors.border,
        fg: "foreground",
      };
    }
    if (variant === "outline") {
      return {
        bg: pressed ? theme.colors.backgroundSecondary : "transparent",
        border: theme.colors.borderStrong,
        fg: "foreground",
      };
    }
    return {
      bg: pressed ? theme.colors.backgroundSecondary : "transparent",
      border: "transparent",
      fg: "primary",
    };
  };

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled: blocked, busy: loading }}
      disabled={blocked}
      onPress={blocked ? undefined : onPress}
      style={({ pressed }) => {
        const c = resolveColors(pressed);
        return [
          {
            minHeight: height,
            minWidth: minTouchTarget,
            paddingHorizontal,
            borderRadius: theme.radius.md,
            borderWidth: variant === "text" ? 0 : theme.layout.borderWidth,
            borderColor: c.border,
            backgroundColor: c.bg,
            flexDirection: "row",
            alignItems: "center",
            justifyContent: "center",
            gap: theme.spacing.sm,
            alignSelf: fullWidth ? "stretch" : "flex-start",
          },
          style,
        ];
      }}
    >
      {loading ? (
        <ActivityIndicator
          size="small"
          color={
            variant === "primary" && !blocked
              ? theme.colors.primaryForeground
              : theme.colors.foreground
          }
        />
      ) : leftIcon ? (
        <AppIcon
          name={leftIcon}
          size="sm"
          color={blocked ? "disabledForeground" : variant === "primary" ? "primaryForeground" : variant === "text" ? "primary" : "foreground"}
        />
      ) : null}
      <AppText
        variant="button"
        color={blocked ? "disabledForeground" : variant === "primary" ? "primaryForeground" : variant === "text" ? "primary" : "foreground"}
      >
        {label}
      </AppText>
    </Pressable>
  );
}

export const PrimaryButton = (props: BaseButtonProps) => (
  <ButtonBase variant="primary" {...props} />
);
export const SecondaryButton = (props: BaseButtonProps) => (
  <ButtonBase variant="secondary" {...props} />
);
export const OutlineButton = (props: BaseButtonProps) => (
  <ButtonBase variant="outline" {...props} />
);
export const TextButton = (props: BaseButtonProps) => (
  <ButtonBase variant="text" {...props} />
);

export interface IconButtonProps {
  readonly icon: AppIconName;
  readonly accessibilityLabel: string;
  readonly onPress?: () => void;
  readonly disabled?: boolean;
  readonly style?: StyleProp<ViewStyle>;
}

export function IconButton({
  icon,
  accessibilityLabel,
  onPress,
  disabled = false,
  style,
}: IconButtonProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={disabled ? undefined : onPress}
      style={({ pressed }) => [
        {
          width: minTouchTarget,
          height: minTouchTarget,
          borderRadius: theme.radius.pill,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: pressed
            ? theme.colors.backgroundSecondary
            : "transparent",
          borderWidth: theme.layout.borderWidth,
          borderColor: disabled ? theme.colors.border : theme.colors.borderStrong,
        },
        style,
      ]}
    >
      <AppIcon
        name={icon}
        size="md"
        color={disabled ? "disabledForeground" : "foreground"}
      />
    </Pressable>
  );
}

export interface FloatingActionButtonProps {
  readonly icon: AppIconName;
  readonly label?: string;
  readonly accessibilityLabel: string;
  readonly onPress?: () => void;
  readonly disabled?: boolean;
}

export function FloatingActionButton({
  icon,
  label,
  accessibilityLabel,
  onPress,
  disabled = false,
}: FloatingActionButtonProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <View style={{ alignSelf: "flex-end" }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={accessibilityLabel}
        accessibilityState={{ disabled }}
        disabled={disabled}
        onPress={disabled ? undefined : onPress}
        style={({ pressed }) => [
          {
            minHeight: Math.max(minTouchTarget, 52),
            minWidth: Math.max(minTouchTarget, 52),
            paddingHorizontal: label ? theme.spacing.lg : theme.spacing.md,
            borderRadius: theme.radius.pill,
            backgroundColor: disabled
              ? theme.colors.disabledBackground
              : pressed
                ? theme.colors.primaryPressed
                : theme.colors.primary,
            flexDirection: "row",
            alignItems: "center",
            justifyContent: "center",
            gap: theme.spacing.sm,
            ...theme.shadows.elevated,
          },
        ]}
      >
        <AppIcon
          name={icon}
          size="md"
          color={disabled ? "disabledForeground" : "primaryForeground"}
        />
        {label ? (
          <AppText
            variant="button"
            color={disabled ? "disabledForeground" : "primaryForeground"}
          >
            {label}
          </AppText>
        ) : null}
      </Pressable>
    </View>
  );
}
