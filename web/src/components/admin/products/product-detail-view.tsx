"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Badge, Button, Card } from "@/components/ui";
import { getPublicationStatusMeta } from "@/lib/admin/product-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type { ProductDetail } from "@/types/products";

export interface ProductDetailViewProps {
  readonly admin: AdminMeResponse;
  readonly productId: string;
}

export function ProductDetailView({ admin, productId }: ProductDetailViewProps) {
  const [product, setProduct] = useState<ProductDetail | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await fetch(`/api/admin/products/${productId}`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (!res.ok) {
          const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
          setErrorMsg(body.error?.message ?? "Product could not be loaded.");
          return;
        }
        setProduct((await res.json()) as ProductDetail);
      } catch {
        if (!controller.signal.aborted) setErrorMsg("Network error loading product.");
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [productId]);

  if (isLoading) {
    return (
      <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">
        Loading product…
      </Card>
    );
  }
  if (errorMsg || !product) {
    return (
      <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
        <p role="alert" className="text-sm text-error">{errorMsg ?? "Product not found."}</p>
        <Link href="/admin/products">
          <Button variant="secondary" size="sm">Back to Products</Button>
        </Link>
      </Card>
    );
  }

  const statusMeta = getPublicationStatusMeta(product.publication_status);
  const canEdit =
    product.publication_status === "draft"
      ? hasAdminPermission(admin.permissions, "catalogue.products.update_draft")
      : hasAdminPermission(admin.permissions, "catalogue.products.update_published");

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="type-h2 text-foreground">{product.name}</h1>
            <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
          </div>
          <p className="type-body-sm text-muted-foreground">
            /{product.slug} · {product.category_name} · {product.brand_name ?? "Unbranded"}
          </p>
        </div>
        <div className="flex gap-2">
          <Link href="/admin/products"><Button variant="secondary" size="sm">All Products</Button></Link>
          {canEdit ? (
            <Link href={`/admin/products/${product.id}/edit`}><Button variant="primary" size="sm">Edit Product</Button></Link>
          ) : null}
        </div>
      </div>

      <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
        <h2 className="type-h4 text-foreground">Overview</h2>
        <p className="text-sm text-foreground">{product.short_description ?? "No short description set."}</p>
        <p className="type-body-sm text-muted-foreground">{product.description ?? "No detailed description set."}</p>
        <p className="text-xs text-muted-foreground">
          Model: {product.manufacturer_model_number ?? "—"} · Variants: {product.active_variant_count}/{product.variant_count} · Media: {product.media_count} · Attributes: {product.attribute_count} · Active Offers: {product.active_offer_count}
        </p>
      </Card>

      <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
        <div className="flex items-center justify-between gap-2">
          <h2 className="type-h4 text-foreground">Publication Readiness</h2>
          <Badge variant={product.readiness.is_ready ? "success" : "warning"}>
            {product.readiness.is_ready ? "Ready" : `${product.readiness.blocking_issues.length} Blocking Issue(s)`}
          </Badge>
        </div>
        {product.readiness.blocking_issues.length > 0 ? (
          <ul className="space-y-1 text-xs text-error">
            {product.readiness.blocking_issues.map((i) => <li key={i.code}>• {i.message}</li>)}
          </ul>
        ) : null}
        {product.readiness.warnings.length > 0 ? (
          <ul className="space-y-1 text-xs text-warning">
            {product.readiness.warnings.map((w) => <li key={w.code}>• {w.message}</li>)}
          </ul>
        ) : null}
      </Card>
    </div>
  );
}
