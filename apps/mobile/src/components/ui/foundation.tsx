import type { ReactNode } from "react";
import {
  Image,
  KeyboardAvoidingView,
  Platform,
  ScrollView,
  StyleSheet,
  Text,
  View,
  type ImageProps,
  type StyleProp,
  type TextProps,
  type TextStyle,
  type ViewProps,
  type ViewStyle,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { FONT_FAMILIES, type ShadowLevel, type TypographyVariant } from "../../theme";
import { useTheme } from "../../theme/useTheme";

export type TextColorKey =
  | "foreground"
  | "mutedForeground"
  | "primary"
  | "primaryForeground"
  | "accentForeground"
  | "success"
  | "warning"
  | "error"
  | "info"
  | "disabledForeground";

export interface AppTextProps extends TextProps {
  readonly variant?: TypographyVariant;
  readonly color?: TextColorKey;
  readonly align?: TextStyle["textAlign"];
  readonly numeric?: boolean;
  readonly children: ReactNode;
}

function resolveFontFamily(family: "display" | "body"): string | undefined {
  if (family === "display") {
    return Platform.select({
      ios: FONT_FAMILIES.serifFallbackIos,
      android: FONT_FAMILIES.serifFallbackAndroid,
      default: undefined,
    });
  }
  return Platform.select({
    ios: FONT_FAMILIES.sansFallbackIos,
    android: FONT_FAMILIES.sansFallbackAndroid,
    default: undefined,
  });
}

export function AppText({
  variant = "body",
  color = "foreground",
  align,
  numeric = false,
  style,
  allowFontScaling = true,
  children,
  ...rest
}: AppTextProps) {
  const { theme } = useTheme();
  const token = theme.typography[variant];
  return (
    <Text
      allowFontScaling={allowFontScaling}
      style={[
        {
          color: theme.colors[color],
          fontSize: token.fontSize,
          lineHeight: token.lineHeight,
          fontWeight: token.fontWeight,
          letterSpacing: token.letterSpacing,
          fontFamily: resolveFontFamily(token.family),
          textAlign: align,
          fontVariant: numeric ? ["tabular-nums"] : undefined,
        },
        style,
      ]}
      {...rest}
    >
      {children}
    </Text>
  );
}

export interface AppHeadingProps extends Omit<AppTextProps, "variant"> {
  readonly level?: 1 | 2 | 3;
}

export function AppHeading({ level = 1, ...props }: AppHeadingProps) {
  const variant: TypographyVariant =
    level === 1 ? "h1" : level === 2 ? "h2" : "h3";
  return <AppText accessibilityRole="header" variant={variant} {...props} />;
}

export function AppView({ style, ...rest }: ViewProps) {
  return <View style={style} {...rest} />;
}

export interface AppContainerProps extends ViewProps {
  readonly children: ReactNode;
}

export function AppContainer({ style, children, ...rest }: AppContainerProps) {
  const { theme } = useTheme();
  return (
    <View
      style={[
        {
          width: "100%",
          maxWidth: theme.layout.maxContentWidth,
          alignSelf: "center",
          paddingHorizontal: theme.layout.screenPaddingHorizontal,
        },
        style,
      ]}
      {...rest}
    >
      {children}
    </View>
  );
}

export interface AppScreenProps {
  readonly scrollable?: boolean;
  readonly keyboardAware?: boolean;
  readonly edges?: ReadonlyArray<"top" | "bottom" | "left" | "right">;
  readonly contentStyle?: StyleProp<ViewStyle>;
  readonly children: ReactNode;
}

export function AppScreen({
  scrollable = true,
  keyboardAware = false,
  edges = ["top", "left", "right"],
  contentStyle,
  children,
}: AppScreenProps) {
  const { theme } = useTheme();
  const inner = scrollable ? (
    <ScrollView
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={[
        {
          paddingHorizontal: theme.layout.screenPaddingHorizontal,
          paddingVertical: theme.layout.screenPaddingVertical,
          gap: theme.spacing.lg,
          flexGrow: 1,
        },
        contentStyle,
      ]}
    >
      {children}
    </ScrollView>
  ) : (
    <View
      style={[
        {
          flex: 1,
          paddingHorizontal: theme.layout.screenPaddingHorizontal,
          paddingVertical: theme.layout.screenPaddingVertical,
        },
        contentStyle,
      ]}
    >
      {children}
    </View>
  );

  return (
    <SafeAreaView
      edges={edges}
      style={{ flex: 1, backgroundColor: theme.colors.background }}
    >
      {keyboardAware ? (
        <KeyboardAvoidingView
          style={{ flex: 1 }}
          behavior={Platform.OS === "ios" ? "padding" : undefined}
        >
          {inner}
        </KeyboardAvoidingView>
      ) : (
        inner
      )}
    </SafeAreaView>
  );
}

export interface AppDividerProps {
  readonly spacing?: "none" | "sm" | "md" | "lg";
}

export function AppDivider({ spacing = "md" }: AppDividerProps) {
  const { theme } = useTheme();
  const marginVertical =
    spacing === "none" ? 0 : theme.spacing[spacing];
  return (
    <View
      accessibilityRole="none"
      style={{
        height: StyleSheet.hairlineWidth,
        backgroundColor: theme.colors.divider,
        marginVertical,
      }}
    />
  );
}

export type AppIconName =
  | "back"
  | "close"
  | "search"
  | "check"
  | "plus"
  | "warning"
  | "info"
  | "eye"
  | "eye-off"
  | "chevron-down"
  | "home"
  | "projects"
  | "design"
  | "discover"
  | "profile";

const ICON_GLYPHS: Record<AppIconName, string> = {
  back: "←",
  close: "✕",
  search: "⌕",
  check: "✓",
  plus: "+",
  warning: "!",
  info: "i",
  eye: "◉",
  "eye-off": "◎",
  "chevron-down": "▾",
  home: "⌂",
  projects: "▦",
  design: "✦",
  discover: "◈",
  profile: "○",
};

export interface AppIconProps {
  readonly name: AppIconName;
  readonly size?: "sm" | "md" | "lg" | "xl";
  readonly color?: TextColorKey;
  readonly accessibilityLabel?: string;
}

/**
 * Lightweight Unicode glyph icon primitive (zero unapproved icon library dependency).
 */
export function AppIcon({
  name,
  size = "md",
  color = "foreground",
  accessibilityLabel,
}: AppIconProps) {
  const { theme } = useTheme();
  const px = theme.icons[size];
  return (
    <Text
      accessible={Boolean(accessibilityLabel)}
      accessibilityLabel={accessibilityLabel}
      accessibilityElementsHidden={!accessibilityLabel}
      importantForAccessibility={accessibilityLabel ? "yes" : "no-hide-descendants"}
      style={{
        fontSize: px,
        lineHeight: px + 4,
        color: theme.colors[color],
        textAlign: "center",
      }}
    >
      {ICON_GLYPHS[name]}
    </Text>
  );
}

export interface AppImageProps extends Omit<ImageProps, "source"> {
  readonly uri?: string | null;
  readonly alt: string;
  readonly aspectRatio?: number;
  readonly placeholderLabel?: string;
}

export function AppImage({
  uri,
  alt,
  aspectRatio = 4 / 3,
  placeholderLabel = "Image unavailable",
  style,
  ...rest
}: AppImageProps) {
  const { theme } = useTheme();
  const containerStyle: ViewStyle = {
    width: "100%",
    aspectRatio,
    borderRadius: theme.radius.md,
    overflow: "hidden",
    backgroundColor: theme.colors.backgroundSecondary,
    borderWidth: theme.layout.borderWidth,
    borderColor: theme.colors.border,
    alignItems: "center",
    justifyContent: "center",
  };

  if (!uri) {
    return (
      <View
        accessible
        accessibilityRole="image"
        accessibilityLabel={alt}
        style={containerStyle}
      >
        <AppText variant="caption" color="mutedForeground">
          {placeholderLabel}
        </AppText>
      </View>
    );
  }

  return (
    <View style={containerStyle}>
      <Image
        accessibilityLabel={alt}
        source={{ uri }}
        resizeMode="cover"
        style={[{ width: "100%", height: "100%" }, style]}
        {...rest}
      />
    </View>
  );
}

export interface AppSurfaceProps extends ViewProps {
  readonly elevated?: boolean;
  readonly shadow?: ShadowLevel;
  readonly padded?: boolean;
  readonly children: ReactNode;
}

export function AppSurface({
  elevated = false,
  shadow = "none",
  padded = true,
  style,
  children,
  ...rest
}: AppSurfaceProps) {
  const { theme } = useTheme();
  return (
    <View
      style={[
        {
          backgroundColor: elevated
            ? theme.colors.surfaceElevated
            : theme.colors.surface,
          borderRadius: theme.radius.lg,
          borderWidth: theme.layout.borderWidth,
          borderColor: theme.colors.border,
          padding: padded ? theme.spacing.lg : 0,
          ...theme.shadows[shadow],
        },
        style,
      ]}
      {...rest}
    >
      {children}
    </View>
  );
}
