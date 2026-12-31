import { useEffect, useRef } from "react";
import { ActivityIndicator, Animated, Pressable, View } from "react-native";
import { resolveMotionDuration } from "../../theme/motion";
import { useTheme } from "../../theme/useTheme";
import { OutlineButton } from "./buttons";
import { AppIcon, AppText, type TextColorKey } from "./foundation";

export interface LoadingSpinnerProps {
  readonly label?: string;
}

export function LoadingSpinner({ label = "Loading..." }: LoadingSpinnerProps) {
  const { theme } = useTheme();
  return (
    <View
      accessibilityRole="progressbar"
      accessibilityLabel={label}
      style={{
        flexDirection: "row",
        alignItems: "center",
        gap: theme.spacing.sm,
      }}
    >
      <ActivityIndicator size="small" color={theme.colors.primary} />
      <AppText variant="bodySm" color="mutedForeground">
        {label}
      </AppText>
    </View>
  );
}

export interface SkeletonLoaderProps {
  readonly height?: number;
  readonly width?: number | `${number}%`;
}

export function SkeletonLoader({ height = 16, width = "100%" }: SkeletonLoaderProps) {
  const { theme, reduceMotion } = useTheme();
  const opacity = useRef(new Animated.Value(reduceMotion ? 0.8 : 0.45)).current;

  useEffect(() => {
    if (reduceMotion) {
      opacity.setValue(0.8);
      return;
    }
    const dur = resolveMotionDuration(theme.motion.slow * 2, reduceMotion);
    const anim = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 0.9, duration: dur, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 0.45, duration: dur, useNativeDriver: true }),
      ]),
    );
    anim.start();
    return () => anim.stop();
  }, [opacity, reduceMotion, theme.motion.slow]);

  return (
    <Animated.View
      accessibilityLabel="Loading placeholder"
      style={{
        height,
        width,
        borderRadius: theme.radius.sm,
        backgroundColor: theme.colors.muted,
        opacity,
      }}
    />
  );
}

export interface StateBlockProps {
  readonly title: string;
  readonly message: string;
  readonly actionLabel?: string;
  readonly onAction?: () => void;
}

export function EmptyState({ title, message, actionLabel, onAction }: StateBlockProps) {
  const { theme } = useTheme();
  return (
    <View
      style={{
        borderWidth: theme.layout.borderWidth,
        borderStyle: "dashed",
        borderColor: theme.colors.borderStrong,
        borderRadius: theme.radius.lg,
        padding: theme.spacing.xl,
        gap: theme.spacing.sm,
        alignItems: "center",
        backgroundColor: theme.colors.surface,
      }}
    >
      <AppText variant="h3" align="center">
        {title}
      </AppText>
      <AppText variant="bodySm" color="mutedForeground" align="center">
        {message}
      </AppText>
      {actionLabel && onAction ? (
        <OutlineButton label={actionLabel} onPress={onAction} size="sm" />
      ) : null}
    </View>
  );
}

export function ErrorState({ title, message, actionLabel, onAction }: StateBlockProps) {
  const { theme } = useTheme();
  return (
    <View
      accessibilityRole="alert"
      style={{
        borderWidth: theme.layout.borderWidth,
        borderColor: theme.colors.errorBorder,
        borderRadius: theme.radius.lg,
        padding: theme.spacing.lg,
        gap: theme.spacing.sm,
        backgroundColor: theme.colors.errorSurface,
      }}
    >
      <AppText variant="h3" color="error">
        {title}
      </AppText>
      <AppText variant="bodySm" color="foreground">
        {message}
      </AppText>
      {actionLabel && onAction ? (
        <OutlineButton label={actionLabel} onPress={onAction} size="sm" />
      ) : null}
    </View>
  );
}

export function OfflineState({
  title = "You are offline",
  message = "Check your connection and retry when ready. Saved data was not modified.",
  actionLabel,
  onAction,
}: Partial<StateBlockProps>) {
  return (
    <InlineAlert
      tone="warning"
      title={title}
      message={message}
      actionLabel={actionLabel}
      onAction={onAction}
    />
  );
}

export interface InlineAlertProps {
  readonly tone?: "info" | "success" | "warning" | "error";
  readonly title: string;
  readonly message: string;
  readonly actionLabel?: string;
  readonly onAction?: () => void;
}

export function InlineAlert({
  tone = "info",
  title,
  message,
  actionLabel,
  onAction,
}: InlineAlertProps) {
  const { theme } = useTheme();
  const map: Record<
    "info" | "success" | "warning" | "error",
    { readonly bg: string; readonly border: string; readonly fg: TextColorKey }
  > = {
    info: { bg: theme.colors.infoSurface, border: theme.colors.infoBorder, fg: "info" },
    success: { bg: theme.colors.successSurface, border: theme.colors.successBorder, fg: "success" },
    warning: { bg: theme.colors.warningSurface, border: theme.colors.warningBorder, fg: "warning" },
    error: { bg: theme.colors.errorSurface, border: theme.colors.errorBorder, fg: "error" },
  };
  const palette = map[tone];
  return (
    <View
      accessibilityRole={tone === "error" ? "alert" : "text"}
      style={{
        borderWidth: theme.layout.borderWidth,
        borderColor: palette.border,
        backgroundColor: palette.bg,
        borderRadius: theme.radius.md,
        padding: theme.spacing.md,
        gap: theme.spacing.xs,
      }}
    >
      <AppText variant="label" color={palette.fg}>
        {title}
      </AppText>
      <AppText variant="bodySm" color="foreground">
        {message}
      </AppText>
      {actionLabel && onAction ? (
        <OutlineButton label={actionLabel} onPress={onAction} size="sm" />
      ) : null}
    </View>
  );
}

export interface ProgressBarProps {
  readonly label: string;
  readonly value: number;
  readonly max: number;
}

export function ProgressBar({ label, value, max }: ProgressBarProps) {
  const { theme } = useTheme();
  const safePct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  return (
    <View style={{ gap: theme.spacing.xs }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        <AppText variant="caption" color="mutedForeground">
          {label}
        </AppText>
        <AppText variant="caption" numeric>
          {Math.round(safePct)}%
        </AppText>
      </View>
      <View
        accessibilityRole="progressbar"
        accessibilityLabel={label}
        accessibilityValue={{ min: 0, max: 100, now: Math.round(safePct) }}
        style={{
          height: 8,
          borderRadius: theme.radius.pill,
          backgroundColor: theme.colors.muted,
          overflow: "hidden",
        }}
      >
        <View
          style={{
            height: "100%",
            width: `${safePct}%`,
            borderRadius: theme.radius.pill,
            backgroundColor: theme.colors.primary,
          }}
        />
      </View>
    </View>
  );
}

export interface ToastNotificationProps {
  readonly visible: boolean;
  readonly message: string;
  readonly tone?: "info" | "success" | "warning" | "error";
  readonly onDismiss: () => void;
}

export function ToastNotification({
  visible,
  message,
  tone = "info",
  onDismiss,
}: ToastNotificationProps) {
  const { theme, minTouchTarget } = useTheme();
  if (!visible) return null;
  return (
    <View
      accessibilityLiveRegion="polite"
      style={{
        backgroundColor:
          tone === "error"
            ? theme.colors.errorSurface
            : tone === "success"
              ? theme.colors.successSurface
              : theme.colors.surfaceElevated,
        borderWidth: theme.layout.borderWidth,
        borderColor:
          tone === "error"
            ? theme.colors.errorBorder
            : tone === "success"
              ? theme.colors.successBorder
              : theme.colors.borderStrong,
        borderRadius: theme.radius.md,
        paddingLeft: theme.spacing.md,
        paddingRight: theme.spacing.xs,
        flexDirection: "row",
        alignItems: "center",
        justifyContent: "space-between",
        ...theme.shadows.elevated,
      }}
    >
      <AppText variant="bodySm" style={{ flex: 1, paddingVertical: theme.spacing.sm }}>
        {message}
      </AppText>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Dismiss notification"
        onPress={onDismiss}
        style={{
          minWidth: minTouchTarget,
          minHeight: minTouchTarget,
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <AppIcon name="close" size="sm" color="foreground" />
      </Pressable>
    </View>
  );
}
