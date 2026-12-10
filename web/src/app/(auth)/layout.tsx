import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AuthLayout } from "@/components/auth/auth-layout";

export const metadata: Metadata = {
  robots: {
    index: false,
    follow: false,
  },
};

interface AuthRouteLayoutProps {
  readonly children: ReactNode;
}

export default function AuthRouteLayout({ children }: AuthRouteLayoutProps) {
  return <AuthLayout>{children}</AuthLayout>;
}
