"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";

interface AdminAccessContextValue {
  readonly roles: ReadonlyArray<string>;
  readonly permissions: ReadonlyArray<string>;
  readonly aal: string | null;
  readonly hasPermission: (permission: string) => boolean;
}

const AdminAccessContext = createContext<AdminAccessContextValue | null>(null);

export interface AdminAccessProviderProps {
  readonly admin: AdminMeResponse;
  readonly children: ReactNode;
}

/**
 * UX-only context hydrated strictly from server-verified `/api/v1/admin/me` data.
 * Never acts as a security boundary; every API endpoint and Server Component re-verifies RBAC.
 */
export function AdminAccessProvider({
  admin,
  children,
}: AdminAccessProviderProps) {
  const value = useMemo<AdminAccessContextValue>(
    () => ({
      roles: admin.roles,
      permissions: admin.permissions,
      aal: admin.aal,
      hasPermission: (permission: string) =>
        hasAdminPermission(admin.permissions, permission),
    }),
    [admin.aal, admin.permissions, admin.roles],
  );

  return (
    <AdminAccessContext.Provider value={value}>
      {children}
    </AdminAccessContext.Provider>
  );
}

export function useAdminPermissions(): AdminAccessContextValue {
  const ctx = useContext(AdminAccessContext);
  if (!ctx) {
    return {
      roles: [],
      permissions: [],
      aal: null,
      hasPermission: () => false,
    };
  }
  return ctx;
}

export interface PermissionGuardProps {
  readonly permission: string;
  readonly fallback?: ReactNode;
  readonly children: ReactNode;
}

export function PermissionGuard({
  permission,
  fallback = null,
  children,
}: PermissionGuardProps) {
  const { hasPermission } = useAdminPermissions();
  return hasPermission(permission) ? <>{children}</> : <>{fallback}</>;
}
