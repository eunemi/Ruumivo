import type { Session, User } from "@supabase/supabase-js";
import { router } from "expo-router";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { AppState, Linking } from "react-native";
import { loadMobileAppConfig, type MobileAppConfig } from "../config/env";
import {
  mapPasswordResetRequestError,
  mapPasswordUpdateError,
  mapSignInError,
  mapSignUpError,
} from "../lib/auth/errors";
import {
  MOBILE_AUTH_CALLBACK_URL,
  parseAuthCallbackUrl,
  sanitizeMobileRedirect,
} from "../lib/auth/redirects";
import { AuthSessionManager } from "../services/auth-session-manager";
import { AuthenticatedApiClient } from "../services/authenticated-api-client";
import { OnboardingStorage } from "../services/secure-storage";
import { getMobileSupabaseClient } from "../services/supabase-client";
import { MobileLogger } from "../utils/logger";

export type MobileAuthStatus =
  | "loading"
  | "onboarding"
  | "unauthenticated"
  | "email_verification_required"
  | "authenticated"
  | "recovery"
  | "session_expired"
  | "unavailable";

export interface AuthActionResult {
  readonly ok: boolean;
  readonly message?: string;
  readonly status?: MobileAuthStatus;
}

export interface MobileAuthContextValue {
  readonly status: MobileAuthStatus;
  readonly config: MobileAppConfig;
  readonly session: Session | null;
  readonly user: User | null;
  readonly pendingEmail: string | null;
  readonly onboardingCompleted: boolean;
  readonly authenticatedApi: AuthenticatedApiClient | null;
  readonly signIn: (email: string, password: string) => Promise<AuthActionResult>;
  readonly signUp: (params: {
    readonly fullName: string;
    readonly email: string;
    readonly password: string;
  }) => Promise<AuthActionResult>;
  readonly resendVerification: (email: string) => Promise<AuthActionResult>;
  readonly requestPasswordReset: (email: string) => Promise<AuthActionResult>;
  readonly updatePassword: (newPassword: string) => Promise<AuthActionResult>;
  readonly handleCallbackUrl: (rawUrl: string) => Promise<AuthActionResult>;
  readonly signOut: () => Promise<void>;
  readonly completeOnboarding: () => Promise<void>;
  readonly skipOnboarding: () => Promise<void>;
}

const MobileAuthContext = createContext<MobileAuthContextValue | null>(null);

export interface MobileAuthProviderProps {
  readonly children: ReactNode;
}

/**
 * Central Supabase-backed mobile auth & session lifecycle provider.
 * Uses hardware-backed SecureStore chunking, PKCE deep links, AppState refresh,
 * single-flight AuthSessionManager, and strict account-switch cleanup.
 */
export function MobileAuthProvider({ children }: MobileAuthProviderProps) {
  const config = useMemo(() => loadMobileAppConfig(), []);
  const logger = useMemo(() => new MobileLogger(config.isDevelopment), [config.isDevelopment]);
  const supabase = useMemo(() => getMobileSupabaseClient(config), [config]);

  const [status, setStatus] = useState<MobileAuthStatus>("loading");
  const [session, setSession] = useState<Session | null>(null);
  const [onboardingCompleted, setOnboardingCompleted] = useState(false);
  const [pendingEmail, setPendingEmail] = useState<string | null>(null);
  const sessionManagerRef = useRef<AuthSessionManager | null>(null);

  const manager = useMemo<AuthSessionManager | null>(() => {
    if (!supabase) return null;
    const mgr = new AuthSessionManager({
      driver: {
        getAccessToken: async () => {
          const { data } = await supabase.auth.getSession();
          return data.session?.access_token ?? null;
        },
        refreshSession: async () => {
          const { data, error } = await supabase.auth.refreshSession();
          if (error || !data.session) {
            return { accessToken: null, userId: null };
          }
          return {
            accessToken: data.session.access_token,
            userId: data.session.user.id,
          };
        },
        signOut: async () => {
          await supabase.auth.signOut();
        },
      },
      onAccountChanged: (prevUserId, nextUserId) => {
        if (prevUserId && prevUserId !== nextUserId) {
          logger.info("Authenticated account switched; clearing in-memory state");
          setPendingEmail(null);
        }
      },
      onSessionExpired: () => {
        setSession(null);
        setStatus("session_expired");
      },
    });
    return mgr;
  }, [supabase, logger]);

  useEffect(() => {
    sessionManagerRef.current = manager;
  }, [manager]);

  const authenticatedApi = useMemo(() => {
    if (!manager) return null;
    return new AuthenticatedApiClient({
      baseUrl: config.apiBaseUrl,
      sessionManager: manager,
      logger,
    });
  }, [manager, config.apiBaseUrl, logger]);

  useEffect(() => {
    let active = true;
    OnboardingStorage.isCompleted().then(async (done) => {
      if (!active) return;
      setOnboardingCompleted(done);

      if (!supabase) {
        setStatus(done ? "unavailable" : "onboarding");
        return;
      }

      try {
        const { data, error } = await supabase.auth.getSession();
        if (!active) return;
        if (error) {
          setStatus(done ? "unavailable" : "onboarding");
          return;
        }
        const restored = data.session;
        setSession(restored);
        sessionManagerRef.current?.trackUser(restored?.user.id ?? null);
        if (restored) {
          setStatus("authenticated");
        } else {
          setStatus(done ? "unauthenticated" : "onboarding");
        }
      } catch {
        if (active) setStatus(done ? "unavailable" : "onboarding");
      }
    });

    if (!supabase) {
      return () => {
        active = false;
      };
    }

    const { data: sub } = supabase.auth.onAuthStateChange((event, nextSession) => {
      if (!active) return;
      setSession(nextSession);
      sessionManagerRef.current?.trackUser(nextSession?.user.id ?? null);
      if (event === "PASSWORD_RECOVERY") {
        setStatus("recovery");
      } else if (event === "SIGNED_OUT") {
        setStatus((prev) => (prev === "session_expired" ? prev : "unauthenticated"));
      } else if (nextSession) {
        setStatus("authenticated");
      }
    });

    return () => {
      active = false;
      sub.subscription.unsubscribe();
    };
  }, [supabase]);

  // Manage Supabase auto-refresh strictly while app is foregrounded.
  useEffect(() => {
    if (!supabase) return;
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        supabase.auth.startAutoRefresh();
      } else {
        supabase.auth.stopAutoRefresh();
      }
    });
    return () => {
      sub.remove();
    };
  }, [supabase]);

  const handleCallbackUrl = useCallback(
    async (rawUrl: string): Promise<AuthActionResult> => {
      const parsed = parseAuthCallbackUrl(rawUrl);
      if (!parsed.ok) {
        return { ok: false, message: parsed.message };
      }
      if (!supabase) {
        return {
          ok: false,
          message: "Authentication backend is not configured in this environment.",
          status: "unavailable",
        };
      }
      const { error } = await supabase.auth.exchangeCodeForSession(parsed.code);
      if (error) {
        return {
          ok: false,
          message: "This authentication link is invalid, expired, or already used. Request a fresh link.",
        };
      }
      if (parsed.flowType === "recovery") {
        setStatus("recovery");
        return { ok: true, status: "recovery" };
      }
      setStatus("authenticated");
      return { ok: true, status: "authenticated" };
    },
    [supabase],
  );

  // Listen for incoming ruumivo://auth/callback links while running.
  useEffect(() => {
    const sub = Linking.addEventListener("url", (event) => {
      if (event.url.toLowerCase().startsWith("ruumivo://auth/callback")) {
        void handleCallbackUrl(event.url).then((res) => {
          if (res.ok && res.status === "recovery") {
            router.replace("/(auth)/reset-password");
          } else if (res.ok) {
            router.replace("/(tabs)");
          }
        });
      }
    });
    return () => sub.remove();
  }, [handleCallbackUrl]);

  const signIn = useCallback(
    async (email: string, password: string): Promise<AuthActionResult> => {
      if (!supabase) {
        return {
          ok: false,
          message: "Supabase authentication is not configured yet in apps/mobile/.env.local.",
          status: "unavailable",
        };
      }
      const { data, error } = await supabase.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (error || !data.session) {
        if (error && (error as { code?: string }).code === "email_not_confirmed") {
          setPendingEmail(email.trim());
          setStatus("email_verification_required");
        }
        return { ok: false, message: mapSignInError(error) };
      }
      setSession(data.session);
      setPendingEmail(null);
      setStatus("authenticated");
      return { ok: true, status: "authenticated" };
    },
    [supabase],
  );

  const signUp = useCallback(
    async (params: {
      readonly fullName: string;
      readonly email: string;
      readonly password: string;
    }): Promise<AuthActionResult> => {
      if (!supabase) {
        return {
          ok: false,
          message: "Supabase authentication is not configured yet in apps/mobile/.env.local.",
          status: "unavailable",
        };
      }
      const email = params.email.trim();
      const { data, error } = await supabase.auth.signUp({
        email,
        password: params.password,
        options: {
          emailRedirectTo: MOBILE_AUTH_CALLBACK_URL,
          data: { full_name: params.fullName.trim() },
        },
      });
      if (error) {
        const mapped = mapSignUpError(error);
        if (mapped.ambiguousExistingAccount) {
          setPendingEmail(email);
          setStatus("email_verification_required");
          return {
            ok: true,
            message: mapped.message,
            status: "email_verification_required",
          };
        }
        return { ok: false, message: mapped.message };
      }
      if (!data.session) {
        setPendingEmail(email);
        setStatus("email_verification_required");
        return {
          ok: true,
          message: "If eligible, a verification email has been sent. Open it to activate your account.",
          status: "email_verification_required",
        };
      }
      setSession(data.session);
      setStatus("authenticated");
      return { ok: true, status: "authenticated" };
    },
    [supabase],
  );

  const resendVerification = useCallback(
    async (email: string): Promise<AuthActionResult> => {
      if (!supabase) {
        return { ok: false, message: "Authentication backend is not configured." };
      }
      const { error } = await supabase.auth.resend({
        type: "signup",
        email: email.trim(),
        options: { emailRedirectTo: MOBILE_AUTH_CALLBACK_URL },
      });
      if (error) {
        const mapped = mapPasswordResetRequestError(error);
        if (mapped) return { ok: false, message: mapped };
      }
      return {
        ok: true,
        message: "If an unverified account exists for this email, a confirmation link has been sent.",
      };
    },
    [supabase],
  );

  const requestPasswordReset = useCallback(
    async (email: string): Promise<AuthActionResult> => {
      if (!supabase) {
        return { ok: false, message: "Authentication backend is not configured." };
      }
      const { error } = await supabase.auth.resetPasswordForEmail(email.trim(), {
        redirectTo: MOBILE_AUTH_CALLBACK_URL,
      });
      if (error) {
        const surfaced = mapPasswordResetRequestError(error);
        if (surfaced) return { ok: false, message: surfaced };
      }
      return {
        ok: true,
        message: "If an account exists for this email, password reset instructions have been sent.",
      };
    },
    [supabase],
  );

  const updatePassword = useCallback(
    async (newPassword: string): Promise<AuthActionResult> => {
      if (!supabase) {
        return { ok: false, message: "Authentication backend is not configured." };
      }
      const { error } = await supabase.auth.updateUser({ password: newPassword });
      if (error) {
        const mapped = mapPasswordUpdateError(error);
        if (mapped.sessionExpired) {
          setSession(null);
          setStatus("session_expired");
        }
        return { ok: false, message: mapped.message };
      }
      setStatus("authenticated");
      return { ok: true, message: "Password updated successfully.", status: "authenticated" };
    },
    [supabase],
  );

  const signOut = useCallback(async () => {
    if (manager) {
      await manager.signOut();
    }
    setSession(null);
    setPendingEmail(null);
    setStatus("unauthenticated");
  }, [manager]);

  const finishOnboarding = useCallback(async () => {
    await OnboardingStorage.markCompleted();
    setOnboardingCompleted(true);
    setStatus((prev) => {
      if (prev === "authenticated") return prev;
      return supabase ? "unauthenticated" : "unavailable";
    });
  }, [supabase]);

  const value = useMemo<MobileAuthContextValue>(
    () => ({
      status,
      config,
      session,
      user: session?.user ?? null,
      pendingEmail,
      onboardingCompleted,
      authenticatedApi,
      signIn,
      signUp,
      resendVerification,
      requestPasswordReset,
      updatePassword,
      handleCallbackUrl,
      signOut,
      completeOnboarding: finishOnboarding,
      skipOnboarding: finishOnboarding,
    }),
    [
      status,
      config,
      session,
      pendingEmail,
      onboardingCompleted,
      authenticatedApi,
      signIn,
      signUp,
      resendVerification,
      requestPasswordReset,
      updatePassword,
      handleCallbackUrl,
      signOut,
      finishOnboarding,
    ],
  );

  return (
    <MobileAuthContext.Provider value={value}>
      {children}
    </MobileAuthContext.Provider>
  );
}

export function useAuth(): MobileAuthContextValue {
  const ctx = useContext(MobileAuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside MobileAuthProvider.");
  }
  return ctx;
}

export function useSession() {
  const { session, user, status } = useAuth();
  return { session, user, status };
}

/**
 * Prevents protected screens from flashing during session restoration and redirects
 * strictly to allowlisted internal routes.
 */
export function useProtectedRoute(intendedPath = "/(tabs)") {
  const { status } = useAuth();
  useEffect(() => {
    if (status === "loading") return;
    if (status === "onboarding") {
      router.replace("/onboarding");
    } else if (status === "session_expired") {
      router.replace("/(auth)/session-expired");
    } else if (status === "unauthenticated") {
      const safe = sanitizeMobileRedirect(intendedPath, "/(tabs)");
      router.replace({ pathname: "/(auth)/login", params: { next: safe } });
    } else if (status === "email_verification_required") {
      router.replace("/(auth)/verify-email");
    }
  }, [status, intendedPath]);
  return status;
}
