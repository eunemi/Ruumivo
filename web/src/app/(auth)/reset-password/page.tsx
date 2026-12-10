import type { Metadata } from "next";
import {
  ResetPasswordForm,
  type ResetPasswordRecoveryStatus,
} from "@/components/auth/reset-password-form";
import { getVerifiedAuthContext } from "@/lib/supabase/auth-context";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Reset Password — Ruumivo",
  description: "Set a new password for your Ruumivo account.",
  robots: {
    index: false,
    follow: false,
  },
};

interface ResetPasswordPageProps {
  readonly searchParams: Promise<{
    readonly recovery_error?: string;
  }>;
}

export default async function ResetPasswordPage({
  searchParams,
}: ResetPasswordPageProps) {
  const [authContext, resolvedParams] = await Promise.all([
    getVerifiedAuthContext(),
    searchParams,
  ]);

  let recoveryStatus: ResetPasswordRecoveryStatus = "unverified";

  if (!authContext.configured) {
    recoveryStatus = "unconfigured";
  } else if (authContext.user && authContext.hasRecoverySession) {
    recoveryStatus = "valid";
  } else if (resolvedParams.recovery_error === "invalid_or_expired") {
    recoveryStatus = "invalid_or_expired";
  }

  return <ResetPasswordForm recoveryStatus={recoveryStatus} />;
}
