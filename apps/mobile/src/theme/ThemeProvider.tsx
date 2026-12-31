import {
  createContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { AccessibilityInfo, Platform, useColorScheme } from "react-native";
import { darkTheme } from "./darkTheme";
import { lightTheme, type AppTheme } from "./lightTheme";

export type ThemePreference = "light" | "dark" | "system";

export interface ThemeContextValue {
  readonly theme: AppTheme;
  readonly preference: ThemePreference;
  readonly reduceMotion: boolean;
  readonly minTouchTarget: number;
  readonly setPreviewMode?: (mode: "light" | "dark") => void;
}

export const ThemeContext = createContext<ThemeContextValue>({
  theme: lightTheme,
  preference: "light",
  reduceMotion: false,
  minTouchTarget: Platform.OS === "android" ? 48 : 44,
});

export interface ThemeProviderProps {
  /** Defaults strictly to "light" until dark mode screens are fully verified. */
  readonly initialPreference?: ThemePreference;
  readonly children: ReactNode;
}

export function ThemeProvider({
  initialPreference = "light",
  children,
}: ThemeProviderProps) {
  const systemScheme = useColorScheme();
  const [preference, setPreference] = useState<ThemePreference>(initialPreference);
  const [reduceMotion, setReduceMotion] = useState(false);

  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((enabled) => {
        if (active) setReduceMotion(Boolean(enabled));
      })
      .catch(() => {
        // Ignore platform lookup failure cleanly.
      });
    const sub = AccessibilityInfo.addEventListener("reduceMotionChanged", (enabled) => {
      setReduceMotion(Boolean(enabled));
    });
    return () => {
      active = false;
      sub.remove();
    };
  }, []);

  const resolvedMode =
    preference === "system"
      ? systemScheme === "dark"
        ? "dark"
        : "light"
      : preference;

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme: resolvedMode === "dark" ? darkTheme : lightTheme,
      preference,
      reduceMotion,
      minTouchTarget: Platform.OS === "android" ? 48 : 44,
      setPreviewMode: __DEV__ ? (mode) => setPreference(mode) : undefined,
    }),
    [resolvedMode, preference, reduceMotion],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}
