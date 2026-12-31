import { useState } from "react";
import { Platform, Pressable, StyleSheet, Text, View } from "react-native";
import { StatusBanner } from "../../components/status-banner";
import { useMobileConfig } from "../../hooks/use-mobile-config";
import {
  ApiError,
  NetworkError,
  RequestTimeoutError,
} from "../../services/errors";
import {
  RUUMIVO_COLORS,
  RUUMIVO_RADIUS,
  RUUMIVO_SPACING,
  RUUMIVO_TOUCH_MIN,
} from "../../theme/tokens";
import type { ConnectivityState } from "../../types/api";
import { describeLocalApiHostGuidance } from "../../utils/platform";

/**
 * Development-only backend connectivity probe reusing FastAPI `GET /api/v1/health`.
 * Never initiates paid AI operations or sends private credentials.
 */
export function ConnectivityCard() {
  const { config, apiClient } = useMobileConfig();
  const [state, setState] = useState<ConnectivityState>(() =>
    apiClient.isConfigured
      ? { kind: "idle" }
      : {
          kind: "unconfigured",
          message: describeLocalApiHostGuidance(Platform.OS),
        },
  );

  if (!config.isDevelopment) {
    return null;
  }

  const handleProbe = async () => {
    if (!apiClient.isConfigured) {
      setState({
        kind: "unconfigured",
        message: describeLocalApiHostGuidance(Platform.OS),
      });
      return;
    }
    setState({ kind: "checking" });
    try {
      const health = await apiClient.checkHealth();
      setState({ kind: "connected", health });
    } catch (error) {
      if (error instanceof RequestTimeoutError) {
        setState({ kind: "error", message: error.message });
        return;
      }
      if (error instanceof ApiError) {
        setState({
          kind: "error",
          message: `Server responded with ${error.status} (${error.code}).`,
        });
        return;
      }
      if (error instanceof NetworkError) {
        setState({ kind: "error", message: error.message });
        return;
      }
      setState({ kind: "error", message: "Unexpected connectivity failure." });
    }
  };

  return (
    <View style={styles.card}>
      <Text style={styles.heading}>Development Backend Check</Text>
      <Text style={styles.caption}>
        Environment: {config.appEnv} · Origin:{" "}
        {config.apiBaseUrl ?? "Not configured"}
      </Text>

      {state.kind === "connected" ? (
        <StatusBanner
          tone="success"
          label="Connected"
          message={`${state.health.service} v${state.health.version} responded with status "${state.health.status}".`}
        />
      ) : state.kind === "error" ? (
        <StatusBanner
          tone="error"
          label="Unavailable"
          message={state.message}
        />
      ) : state.kind === "unconfigured" ? (
        <StatusBanner
          tone="warning"
          label="Not Configured"
          message={state.message}
        />
      ) : null}

      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Check FastAPI health endpoint"
        disabled={state.kind === "checking"}
        onPress={() => void handleProbe()}
        style={styles.button}
      >
        <Text style={styles.buttonText}>
          {state.kind === "checking"
            ? "Checking /api/v1/health..."
            : "Check Backend Health"}
        </Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: RUUMIVO_COLORS.surface,
    borderWidth: 1,
    borderColor: RUUMIVO_COLORS.border,
    borderRadius: RUUMIVO_RADIUS.lg,
    padding: RUUMIVO_SPACING.lg,
    gap: RUUMIVO_SPACING.md,
  },
  heading: {
    color: RUUMIVO_COLORS.foreground,
    fontSize: 16,
    fontWeight: "600",
  },
  caption: {
    color: RUUMIVO_COLORS.mutedForeground,
    fontSize: 12,
  },
  button: {
    minHeight: RUUMIVO_TOUCH_MIN,
    borderRadius: RUUMIVO_RADIUS.md,
    backgroundColor: RUUMIVO_COLORS.primary,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: RUUMIVO_SPACING.lg,
  },
  buttonText: {
    color: RUUMIVO_COLORS.primaryForeground,
    fontSize: 14,
    fontWeight: "600",
  },
});
