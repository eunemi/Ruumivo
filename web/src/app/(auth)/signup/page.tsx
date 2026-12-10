import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { SignupForm } from "@/components/auth/signup-form";
import { DEFAULT_AUTHENTICATED_ROUTE } from "@/config/routes";
import { getVerifiedAuthContext } from "@/lib/supabase/auth-context";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Create Account — Ruumivo",
  description:
    "Create a Ruumivo account to organize your rooms, styles, and furniture budgets.",
  robots: {
    index: false,
    follow: false,
  },
};

export default async function SignupPage() {
  const authContext = await getVerifiedAuthContext();

  if (authContext.user) {
    redirect(DEFAULT_AUTHENTICATED_ROUTE);
  }

  return <SignupForm isConfigured={authContext.configured} />;
}
