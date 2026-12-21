"use client";

import Link from "next/link";
import { Badge, Card } from "@/components/ui";
import {
  AdminAccessProvider,
  PermissionGuard,
} from "@/components/admin/admin-access-context";
import type { AdminMeResponse } from "@/types/admin";

/**
 * Minimal protected administrative landing foundation (`PART 13.2`).
 * Complete admin dashboard layout and product CRUD belong to PART 13.3 / PART 13.5.
 */
export function AdminFoundationOverview({
  admin,
}: {
  readonly admin: AdminMeResponse;
}) {
  return (
    <AdminAccessProvider admin={admin}>
      <div className="space-y-6">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="type-h2 text-foreground">Admin Access Verified</h1>
            {admin.roles.map((roleKey) => (
              <Badge key={roleKey} variant="neutral">
                {roleKey}
              </Badge>
            ))}
            <Badge variant={admin.aal === "aal2" ? "success" : "warning"}>
              {admin.aal === "aal2" ? "MFA Verified (aal2)" : "Step-Up Required for Sensitive Ops"}
            </Badge>
          </div>
          <p className="type-body-sm text-muted-foreground">
            Protected administrative routing and server-verified RBAC foundation are active. Full dashboard navigation and catalogue CRUD screens are scheduled for later milestones.
          </p>
        </div>

        <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
          <h2 className="type-h4 text-foreground">Effective Permission Summary</h2>
          <p className="type-body-sm text-muted-foreground">
            Server-resolved grants ({admin.permissions.length} explicit permissions; no wildcard access):
          </p>
          <div className="flex flex-wrap gap-2">
            {admin.permissions.map((perm) => (
              <Badge key={perm} variant="neutral">
                {perm}
              </Badge>
            ))}
          </div>
        </Card>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Furniture Categories</p>
              <p className="type-body-sm text-muted-foreground">
                Organize and manage your furniture catalogue.
              </p>
            </div>
            <Link
              href="/admin/categories"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Furniture Products</p>
              <p className="type-body-sm text-muted-foreground">
                Create, organize, and manage your furniture catalogue.
              </p>
            </div>
            <Link
              href="/admin/products"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Media Library</p>
              <p className="type-body-sm text-muted-foreground">
                Inspect authorized product and category catalogue imagery.
              </p>
            </div>
            <Link
              href="/admin/media"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Product Attributes</p>
              <p className="type-body-sm text-muted-foreground">
                Configure dynamic specifications and category bindings.
              </p>
            </div>
            <Link
              href="/admin/attributes"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Retailer Offers</p>
              <p className="type-body-sm text-muted-foreground">
                Monitor external pricing, freshness, and availability observations.
              </p>
            </div>
            <Link
              href="/admin/offers"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Brands</p>
              <p className="type-body-sm text-muted-foreground">
                Manage furniture manufacturers and commercial brand records.
              </p>
            </div>
            <Link
              href="/admin/brands"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Retailers</p>
              <p className="type-body-sm text-muted-foreground">
                Manage external merchants and approved destination domains.
              </p>
            </div>
            <Link
              href="/admin/retailers"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="catalogue.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">Bulk Imports</p>
              <p className="type-body-sm text-muted-foreground">
                Templates, dry-run validation & CSV/XLSX ingestion (execution requires catalogue.import.execute).
              </p>
            </div>
            <Link
              href="/admin/import"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>

        <PermissionGuard permission="ai.usage.read">
          <Card padding="md" elevation="sm" className="flex items-center justify-between bg-surface">
            <div>
              <p className="font-medium text-foreground">AI Cost Monitoring</p>
              <p className="type-body-sm text-muted-foreground">
                Explicitly authorized via ai.usage.read.
              </p>
            </div>
            <Link
              href="/admin/ai-usage"
              className="text-sm font-medium text-primary underline-offset-4 hover:underline"
            >
              Open
            </Link>
          </Card>
        </PermissionGuard>
      </div>
    </AdminAccessProvider>
  );
}
