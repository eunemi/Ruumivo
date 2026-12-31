import { useEffect, useState } from "react";
import { Keyboard, Platform, Pressable, View } from "react-native";
import { MOBILE_PRIMARY_TABS, type MobileTabDefinition } from "../../config/navigation";
import { useTheme } from "../../theme";
import { AppIcon, AppText } from "../ui";

/**
 * Minimal structural contract matching Expo Router 58 `<Tabs tabBar={...} />`
 * without importing unlisted transitive navigation packages.
 */
export interface MobileTabBarRoute {
  readonly key: string;
  readonly name: string;
}

export interface MobileTabBarProps {
  readonly state: {
    readonly index: number;
    readonly routes: ReadonlyArray<MobileTabBarRoute>;
  };
  readonly descriptors: Readonly<
    Record<
      string,
      {
        readonly options?: {
          readonly title?: string;
          readonly tabBarAccessibilityLabel?: string;
        };
      }
    >
  >;
  readonly emitter: {
    readonly emit: (event: {
      readonly type: "tabPress" | "tabLongPress";
      readonly target: string;
      readonly canPreventDefault?: boolean;
    }) => {
      readonly type?: string;
      readonly target?: string;
      readonly defaultPrevented?: boolean;
    };
  };
  readonly navigateToTab: (routeKey: string) => void;
  readonly insets: {
    readonly top: number;
    readonly right: number;
    readonly bottom: number;
    readonly left: number;
  };
}

const TAB_BY_NAME = new Map<string, MobileTabDefinition>(
  MOBILE_PRIMARY_TABS.map((tab) => [tab.name, tab]),
);

/**
 * Accessible, safe-area-aware, keyboard-aware primary bottom tab bar.
 * Gives the centered `Design` tab a distinct Deep Olive editorial treatment
 * without initiating AI generation on selection.
 */
export function MobileBottomTabBar({
  state,
  descriptors,
  emitter,
  navigateToTab,
  insets,
}: MobileTabBarProps) {
  const { theme, minTouchTarget } = useTheme();
  const [keyboardVisible, setKeyboardVisible] = useState(false);

  useEffect(() => {
    const showEvent = Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    const hideEvent = Platform.OS === "ios" ? "keyboardWillHide" : "keyboardDidHide";
    const showSub = Keyboard.addListener(showEvent, () => setKeyboardVisible(true));
    const hideSub = Keyboard.addListener(hideEvent, () => setKeyboardVisible(false));
    return () => {
      showSub.remove();
      hideSub.remove();
    };
  }, []);

  if (keyboardVisible) {
    return null;
  }

  return (
    <View
      accessibilityRole="tablist"
      accessibilityLabel="Primary navigation"
      style={{
        backgroundColor: theme.colors.surface,
        borderTopWidth: theme.layout.borderWidth,
        borderTopColor: theme.colors.border,
        paddingTop: theme.spacing.xs,
        paddingBottom: Math.max(insets.bottom, theme.spacing.sm),
        paddingHorizontal: theme.spacing.xs,
        flexDirection: "row",
        alignItems: "flex-end",
        justifyContent: "space-between",
        ...theme.shadows.subtle,
      }}
    >
      {state.routes.map((route, idx) => {
        const meta = TAB_BY_NAME.get(route.name);
        if (!meta) {
          return null;
        }
        const isFocused = state.index === idx;
        const desc = descriptors[route.key];
        const label = desc?.options?.title ?? meta.label;
        const a11yLabel =
          desc?.options?.tabBarAccessibilityLabel ?? meta.accessibilityLabel;

        const onPress = () => {
          const event = emitter.emit({
            type: "tabPress",
            target: route.key,
            canPreventDefault: true,
          });
          const prevented = "defaultPrevented" in event && event.defaultPrevented === true;
          if (!isFocused && !prevented) {
            navigateToTab(route.key);
          }
        };

        const onLongPress = () => {
          emitter.emit({
            type: "tabLongPress",
            target: route.key,
          });
        };

        if (meta.featured) {
          return (
            <Pressable
              key={route.key}
              accessibilityRole="tab"
              accessibilityLabel={a11yLabel}
              accessibilityHint={meta.accessibilityHint}
              accessibilityState={{ selected: isFocused }}
              onPress={onPress}
              onLongPress={onLongPress}
              style={({ pressed }) => ({
                flex: 1,
                minHeight: minTouchTarget + 8,
                alignItems: "center",
                justifyContent: "flex-end",
                gap: 4,
                opacity: pressed ? 0.85 : 1,
              })}
            >
              <View
                style={{
                  width: 44,
                  height: 44,
                  marginTop: -16,
                  borderRadius: theme.radius.pill,
                  backgroundColor: isFocused
                    ? theme.colors.primaryPressed
                    : theme.colors.primary,
                  borderWidth: 2,
                  borderColor: isFocused
                    ? theme.colors.accent
                    : theme.colors.surface,
                  alignItems: "center",
                  justifyContent: "center",
                  ...theme.shadows.elevated,
                }}
              >
                <AppIcon name={meta.icon} size="md" color="primaryForeground" />
              </View>
              <AppText
                variant="caption"
                color={isFocused ? "primary" : "foreground"}
                numberOfLines={1}
                style={{ fontWeight: isFocused ? "700" : "600" }}
              >
                {label}
              </AppText>
            </Pressable>
          );
        }

        return (
          <Pressable
            key={route.key}
            accessibilityRole="tab"
            accessibilityLabel={a11yLabel}
            accessibilityHint={meta.accessibilityHint}
            accessibilityState={{ selected: isFocused }}
            onPress={onPress}
            onLongPress={onLongPress}
            style={({ pressed }) => ({
              flex: 1,
              minHeight: minTouchTarget,
              alignItems: "center",
              justifyContent: "center",
              gap: 2,
              borderRadius: theme.radius.md,
              backgroundColor: pressed
                ? theme.colors.backgroundSecondary
                : "transparent",
              paddingVertical: 4,
            })}
          >
            <View
              style={{
                width: 24,
                height: 2,
                borderRadius: theme.radius.pill,
                backgroundColor: isFocused
                  ? theme.colors.primary
                  : "transparent",
                marginBottom: 2,
              }}
            />
            <AppIcon
              name={meta.icon}
              size="md"
              color={isFocused ? "primary" : "mutedForeground"}
            />
            <AppText
              variant="caption"
              color={isFocused ? "primary" : "mutedForeground"}
              numberOfLines={1}
              style={{ fontWeight: isFocused ? "700" : "500" }}
            >
              {label}
            </AppText>
          </Pressable>
        );
      })}
    </View>
  );
}
