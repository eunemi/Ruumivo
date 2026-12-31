import { Component, type ErrorInfo, type ReactNode } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import {
  RUUMIVO_COLORS,
  RUUMIVO_RADIUS,
  RUUMIVO_SPACING,
  RUUMIVO_TOUCH_MIN,
} from "../theme/tokens";

interface AppErrorBoundaryProps {
  readonly children: ReactNode;
}

interface AppErrorBoundaryState {
  readonly hasError: boolean;
}

/**
 * Root React error boundary keeping unexpected runtime failures sanitized.
 */
export class AppErrorBoundary extends Component<
  AppErrorBoundaryProps,
  AppErrorBoundaryState
> {
  override state: AppErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): AppErrorBoundaryState {
    return { hasError: true };
  }

  override componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Error details intentionally withheld from production user surfaces.
  }

  private readonly handleReset = () => {
    this.setState({ hasError: false });
  };

  override render(): ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <View style={styles.container} accessibilityRole="alert">
        <Text style={styles.eyebrow}>RUUMIVO</Text>
        <Text style={styles.title}>Something went wrong</Text>
        <Text style={styles.body}>
          An unexpected issue occurred while loading this screen. No saved room or
          account data was modified.
        </Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Retry loading screen"
          onPress={this.handleReset}
          style={styles.button}
        >
          <Text style={styles.buttonText}>Try Again</Text>
        </Pressable>
      </View>
    );
  }
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: RUUMIVO_COLORS.background,
    padding: RUUMIVO_SPACING.xl,
    justifyContent: "center",
    gap: RUUMIVO_SPACING.md,
  },
  eyebrow: {
    color: RUUMIVO_COLORS.primary,
    fontSize: 12,
    fontWeight: "600",
    letterSpacing: 1.5,
  },
  title: {
    color: RUUMIVO_COLORS.foreground,
    fontSize: 24,
    fontWeight: "600",
  },
  body: {
    color: RUUMIVO_COLORS.mutedForeground,
    fontSize: 15,
    lineHeight: 22,
  },
  button: {
    marginTop: RUUMIVO_SPACING.sm,
    minHeight: RUUMIVO_TOUCH_MIN,
    borderRadius: RUUMIVO_RADIUS.md,
    backgroundColor: RUUMIVO_COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: RUUMIVO_SPACING.lg,
  },
  buttonText: {
    color: RUUMIVO_COLORS.primaryForeground,
    fontSize: 15,
    fontWeight: "600",
  },
});
