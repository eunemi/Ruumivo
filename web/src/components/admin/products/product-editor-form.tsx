"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { Badge, Button, Card, Input } from "@/components/ui";
import { ProductMediaPanel } from "@/components/admin/media/product-media-panel";
import { ProductSpecsOffersPanel } from "@/components/admin/products/product-specs-offers-panel";
import {
  getPublicationStatusMeta,
  normalizeProductSlug,
  normalizeSku,
  validateProductForm,
  validateVariantForm,
} from "@/lib/admin/product-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import {
  PRODUCT_DESC_MAX_LEN,
  PRODUCT_MODEL_MAX_LEN,
  PRODUCT_NAME_MAX_LEN,
  PRODUCT_SHORT_DESC_MAX_LEN,
  PRODUCT_SLUG_MAX_LEN,
  type ProductDetail,
  type ProductLookupOptions,
} from "@/types/products";

export interface ProductEditorFormProps {
  readonly mode: "create" | "edit";
  readonly admin: AdminMeResponse;
  readonly productId?: string;
}

export function ProductEditorForm({
  mode,
  admin,
  productId,
}: ProductEditorFormProps) {
  const router = useRouter();
  const canManageVariants = hasAdminPermission(admin.permissions, "catalogue.variants.manage");
  const canManageMedia = hasAdminPermission(admin.permissions, "catalogue.media.manage");
  const canManageAttrs = hasAdminPermission(admin.permissions, "catalogue.attributes.manage");
  const canManageOffers = hasAdminPermission(admin.permissions, "catalogue.offers.manage");
  const canPublish = hasAdminPermission(admin.permissions, "catalogue.products.publish");
  const canArchive = hasAdminPermission(admin.permissions, "catalogue.products.archive");
  const canUpdateDraft = hasAdminPermission(admin.permissions, "catalogue.products.update_draft");
  const canUpdatePublished = hasAdminPermission(admin.permissions, "catalogue.products.update_published");

  const [options, setOptions] = useState<ProductLookupOptions | null>(null);
  const [product, setProduct] = useState<ProductDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugManual, setSlugManual] = useState(mode === "edit");
  const [categoryId, setCategoryId] = useState("");
  const [brandId, setBrandId] = useState("");
  const [modelNumber, setModelNumber] = useState("");
  const [shortDesc, setShortDesc] = useState("");
  const [description, setDescription] = useState("");
  const [selectedStyles, setSelectedStyles] = useState<string[]>([]);
  const [selectedRooms, setSelectedRooms] = useState<string[]>([]);

  const [fieldErrors, setFieldErrors] = useState<Record<string, string | undefined>>({});
  const [feedback, setFeedback] = useState<{ readonly type: "success" | "error"; readonly text: string } | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  // Add-variant inline fields (edit mode)
  const [varSku, setVarSku] = useState("");
  const [varName, setVarName] = useState("");
  const [varColorName, setVarColorName] = useState("");
  const [varColorHex, setVarColorHex] = useState("");
  const [varWidthMm, setVarWidthMm] = useState("");
  const [varDepthMm, setVarDepthMm] = useState("");
  const [varHeightMm, setVarHeightMm] = useState("");
  const [varWeightG, setVarWeightG] = useState("");
  const [varDefault, setVarDefault] = useState(false);
  const [varErrors, setVarErrors] = useState<Record<string, string>>({});
  const [varSaving, setVarSaving] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const optRes = await fetch("/api/admin/products/options", {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (!controller.signal.aborted && optRes.ok) {
          setOptions((await optRes.json()) as ProductLookupOptions);
        }

        if (mode === "edit" && productId) {
          const pRes = await fetch(`/api/admin/products/${productId}`, {
            credentials: "same-origin",
            cache: "no-store",
            signal: controller.signal,
          });
          if (controller.signal.aborted) return;
          if (!pRes.ok) {
            const errBody = (await pRes.json().catch(() => ({}))) as { error?: { message?: string } };
            setLoadError(errBody.error?.message ?? "Unable to load product.");
            return;
          }
          const detail = (await pRes.json()) as ProductDetail;
          setProduct(detail);
          setName(detail.name);
          setSlug(detail.slug);
          setCategoryId(detail.category_id);
          setBrandId(detail.brand_id ?? "");
          setModelNumber(detail.manufacturer_model_number ?? "");
          setShortDesc(detail.short_description ?? "");
          setDescription(detail.description ?? "");
          setSelectedStyles([...detail.style_ids]);
          setSelectedRooms([...detail.room_types]);
        }
      } catch {
        if (!controller.signal.aborted) {
          setLoadError("Unable to load catalogue data right now.");
        }
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [mode, productId, refreshTick]);

  const canEditCurrentProduct =
    mode === "create"
      ? hasAdminPermission(admin.permissions, "catalogue.products.create")
      : product?.publication_status === "draft"
        ? canUpdateDraft
        : canUpdatePublished;

  const handleSaveProduct = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFeedback(null);
    const errors = validateProductForm({
      name,
      slug,
      categoryId,
      shortDescription: shortDesc,
      description,
      modelNumber,
    });
    setFieldErrors(errors as Record<string, string | undefined>);
    if (Object.keys(errors).length > 0) return;

    setIsSaving(true);
    try {
      if (mode === "create") {
        const res = await fetch("/api/admin/products", {
          method: "POST",
          credentials: "same-origin",
          cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: name.trim(),
            slug: slug.trim(),
            category_id: categoryId,
            brand_id: brandId || null,
            short_description: shortDesc.trim() || null,
            description: description.trim() || null,
            manufacturer_model_number: modelNumber.trim() || null,
          }),
        });
        const body = (await res.json().catch(() => ({}))) as ProductDetail & {
          error?: { message?: string };
        };
        if (!res.ok) {
          setFeedback({ type: "error", text: body.error?.message ?? "Failed to create product draft." });
          return;
        }
        router.push(`/admin/products/${body.id}/edit`);
        return;
      }

      if (!product) return;
      const patch: Record<string, unknown> = { expected_updated_at: product.updated_at };
      if (name.trim() !== product.name) patch.name = name.trim();
      if (slug.trim() !== product.slug) patch.slug = slug.trim();
      if (categoryId !== product.category_id) patch.category_id = categoryId;
      if ((brandId || null) !== product.brand_id) patch.brand_id = brandId || null;
      if ((shortDesc.trim() || null) !== product.short_description) patch.short_description = shortDesc.trim() || null;
      if ((description.trim() || null) !== product.description) patch.description = description.trim() || null;
      if ((modelNumber.trim() || null) !== product.manufacturer_model_number) {
        patch.manufacturer_model_number = modelNumber.trim() || null;
      }

      const res = await fetch(`/api/admin/products/${product.id}`, {
        method: "PATCH",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const body = (await res.json().catch(() => ({}))) as ProductDetail & {
        error?: { message?: string };
      };
      if (!res.ok) {
        setFeedback({ type: "error", text: body.error?.message ?? "Failed to update product." });
        return;
      }
      setProduct(body);
      setFeedback({ type: "success", text: `Saved draft changes for "${body.name}".` });
    } catch {
      setFeedback({ type: "error", text: "Network error while saving product. Your input is preserved." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveClassifications = async () => {
    if (!product) return;
    setFeedback(null);
    setIsSaving(true);
    try {
      const res = await fetch(`/api/admin/products/${product.id}/classifications`, {
        method: "PUT",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          style_ids: selectedStyles,
          room_types: selectedRooms,
        }),
      });
      const body = (await res.json().catch(() => ({}))) as ProductDetail & {
        error?: { message?: string };
      };
      if (!res.ok) {
        setFeedback({ type: "error", text: body.error?.message ?? "Failed to update classifications." });
        return;
      }
      setProduct(body);
      setFeedback({ type: "success", text: "Style and room compatibility associations saved." });
    } catch {
      setFeedback({ type: "error", text: "Network error while saving classifications." });
    } finally {
      setIsSaving(false);
    }
  };

  const handleAddVariant = async () => {
    if (!product) return;
    const errs = validateVariantForm({
      sku: varSku,
      variantName: varName,
      colorHex: varColorHex,
      widthMm: varWidthMm,
      depthMm: varDepthMm,
      heightMm: varHeightMm,
      weightGrams: varWeightG,
    });
    setVarErrors(errs);
    if (Object.keys(errs).length > 0) return;

    setVarSaving(true);
    setFeedback(null);
    try {
      const res = await fetch(`/api/admin/products/${product.id}/variants`, {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sku: normalizeSku(varSku),
          variant_name: varName.trim(),
          is_default: varDefault,
          color_name: varColorName.trim() || null,
          color_hex: varColorHex.trim() ? varColorHex.trim().toUpperCase() : null,
          width_mm: varWidthMm.trim() ? Number(varWidthMm) : null,
          depth_mm: varDepthMm.trim() ? Number(varDepthMm) : null,
          height_mm: varHeightMm.trim() ? Number(varHeightMm) : null,
          weight_grams: varWeightG.trim() ? Number(varWeightG) : null,
          is_active: true,
        }),
      });
      const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      if (!res.ok) {
        setFeedback({ type: "error", text: body.error?.message ?? "Failed to add variant." });
        return;
      }
      setVarSku("");
      setVarName("");
      setVarColorName("");
      setVarColorHex("");
      setVarWidthMm("");
      setVarDepthMm("");
      setVarHeightMm("");
      setVarWeightG("");
      setVarDefault(false);
      setFeedback({ type: "success", text: "Variant added." });
      setRefreshTick((t) => t + 1);
    } catch {
      setFeedback({ type: "error", text: "Network error while creating variant." });
    } finally {
      setVarSaving(false);
    }
  };

  const handleLifecycle = async (action: "publish" | "unpublish" | "archive" | "restore") => {
    if (!product) return;
    if (!window.confirm(`Confirm ${action} for "${product.name}"?`)) return;
    setFeedback(null);
    setIsSaving(true);
    try {
      const res = await fetch(`/api/admin/products/${product.id}/${action}`, {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_updated_at: product.updated_at,
          reason: `${action} via admin product editor.`,
        }),
      });
      const body = (await res.json().catch(() => ({}))) as ProductDetail & {
        error?: { message?: string };
      };
      if (!res.ok) {
        setFeedback({ type: "error", text: body.error?.message ?? `Failed to ${action} product.` });
        return;
      }
      setProduct(body);
      setFeedback({ type: "success", text: `Product status is now "${body.publication_status}".` });
    } catch {
      setFeedback({ type: "error", text: `Network error during ${action}.` });
    } finally {
      setIsSaving(false);
    }
  };

  if (isLoading) {
    return (
      <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">
        Loading product editor…
      </Card>
    );
  }
  if (loadError) {
    return (
      <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
        <p role="alert" className="text-sm text-error">{loadError}</p>
        <Link href="/admin/products">
          <Button variant="secondary" size="sm">Back to Products</Button>
        </Link>
      </Card>
    );
  }

  const statusMeta = product ? getPublicationStatusMeta(product.publication_status) : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="type-h2 text-foreground">
              {mode === "create" ? "Add Furniture Product" : product?.name ?? "Edit Product"}
            </h1>
            {statusMeta ? <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge> : <Badge variant="warning">New Draft</Badge>}
          </div>
          <p className="type-body-sm text-muted-foreground">
            Saving a draft does not publish the product. Publishing enforces full readiness validation.
          </p>
        </div>
        <Link href="/admin/products">
          <Button variant="secondary" size="sm">Back to Products</Button>
        </Link>
      </div>

      {feedback ? (
        <p
          role={feedback.type === "error" ? "alert" : "status"}
          className={`rounded-xl border p-3 text-sm ${
            feedback.type === "error"
              ? "border-error/30 bg-error-surface text-error"
              : "border-success/30 bg-success-surface text-success"
          }`}
        >
          {feedback.text}
        </p>
      ) : null}

      <form onSubmit={handleSaveProduct} className="space-y-6" noValidate>
        {/* Basic Information */}
        <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
          <h2 className="type-h4 text-foreground">Basic Information</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <Input
              id="prod-name"
              label="Product Name"
              value={name}
              maxLength={PRODUCT_NAME_MAX_LEN}
              disabled={!canEditCurrentProduct}
              onChange={(e) => {
                setName(e.target.value);
                if (mode === "create" && !slugManual) {
                  setSlug(normalizeProductSlug(e.target.value));
                }
              }}
              error={fieldErrors.name}
              required
            />
            <Input
              id="prod-slug"
              label="URL Slug"
              value={slug}
              maxLength={PRODUCT_SLUG_MAX_LEN}
              disabled={!canEditCurrentProduct || product?.publication_status === "published"}
              onChange={(e) => {
                setSlugManual(true);
                setSlug(e.target.value);
              }}
              error={fieldErrors.slug}
              required
            />
            <div className="space-y-1.5">
              <label htmlFor="prod-category" className="text-sm font-medium text-foreground">Category</label>
              <select
                id="prod-category"
                value={categoryId}
                disabled={!canEditCurrentProduct}
                onChange={(e) => setCategoryId(e.target.value)}
                className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="">Select category…</option>
                {(options?.categories ?? []).map((c) => (
                  <option key={c.id} value={c.id}>{c.name}{c.is_active ? "" : " (Inactive)"}</option>
                ))}
              </select>
              {fieldErrors.categoryId ? <p className="text-xs text-error">{fieldErrors.categoryId}</p> : null}
            </div>
            <div className="space-y-1.5">
              <label htmlFor="prod-brand" className="text-sm font-medium text-foreground">Brand (Optional)</label>
              <select
                id="prod-brand"
                value={brandId}
                disabled={!canEditCurrentProduct}
                onChange={(e) => setBrandId(e.target.value)}
                className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="">Unbranded / None</option>
                {(options?.brands ?? []).map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </div>
            <Input
              id="prod-model"
              label="Manufacturer Model Number"
              value={modelNumber}
              maxLength={PRODUCT_MODEL_MAX_LEN}
              disabled={!canEditCurrentProduct}
              onChange={(e) => setModelNumber(e.target.value)}
              error={fieldErrors.modelNumber}
            />
          </div>
        </Card>

        {/* Descriptions */}
        <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
          <h2 className="type-h4 text-foreground">Descriptions</h2>
          <div className="space-y-1.5">
            <label htmlFor="prod-short" className="text-sm font-medium text-foreground">
              Short Description (max {PRODUCT_SHORT_DESC_MAX_LEN})
            </label>
            <textarea
              id="prod-short"
              rows={2}
              maxLength={PRODUCT_SHORT_DESC_MAX_LEN}
              disabled={!canEditCurrentProduct}
              value={shortDesc}
              onChange={(e) => setShortDesc(e.target.value)}
              className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
            {fieldErrors.shortDescription ? <p className="text-xs text-error">{fieldErrors.shortDescription}</p> : null}
          </div>
          <div className="space-y-1.5">
            <label htmlFor="prod-desc" className="text-sm font-medium text-foreground">
              Detailed Description (max {PRODUCT_DESC_MAX_LEN})
            </label>
            <textarea
              id="prod-desc"
              rows={5}
              maxLength={PRODUCT_DESC_MAX_LEN}
              disabled={!canEditCurrentProduct}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
            {fieldErrors.description ? <p className="text-xs text-error">{fieldErrors.description}</p> : null}
          </div>
          {canEditCurrentProduct ? (
            <div className="flex justify-end">
              <Button type="submit" variant="primary" size="sm" disabled={isSaving}>
                {isSaving ? "Saving…" : mode === "create" ? "Save Draft Product" : "Save Product Changes"}
              </Button>
            </div>
          ) : null}
        </Card>
      </form>

      {mode === "edit" && product ? (
        <>
          {/* Classification */}
          <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
            <h2 className="type-h4 text-foreground">Classification</h2>
            <p className="type-body-sm text-muted-foreground">
              Catalogue classification tags (not AI visual similarity scores).
            </p>
            <div className="grid gap-6 md:grid-cols-2">
              <div className="space-y-2">
                <p className="text-sm font-medium text-foreground">Interior Styles</p>
                <div className="flex flex-wrap gap-2">
                  {(options?.styles ?? []).map((st) => {
                    const checked = selectedStyles.includes(st.id);
                    return (
                      <label key={st.id} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1 text-xs">
                        <input
                          type="checkbox"
                          disabled={!canEditCurrentProduct}
                          checked={checked}
                          onChange={(e) =>
                            setSelectedStyles((prev) =>
                              e.target.checked ? [...prev, st.id] : prev.filter((id) => id !== st.id),
                            )
                          }
                          className="accent-primary"
                        />
                        <span>{st.name}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
              <div className="space-y-2">
                <p className="text-sm font-medium text-foreground">Room Compatibility</p>
                <div className="flex flex-wrap gap-2">
                  {(options?.room_types ?? []).map((rt) => {
                    const checked = selectedRooms.includes(rt);
                    return (
                      <label key={rt} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1 text-xs">
                        <input
                          type="checkbox"
                          disabled={!canEditCurrentProduct}
                          checked={checked}
                          onChange={(e) =>
                            setSelectedRooms((prev) =>
                              e.target.checked ? [...prev, rt] : prev.filter((x) => x !== rt),
                            )
                          }
                          className="accent-primary"
                        />
                        <span>{rt.replaceAll("_", " ")}</span>
                      </label>
                    );
                  })}
                </div>
              </div>
            </div>
            {canEditCurrentProduct ? (
              <div className="flex justify-end">
                <Button variant="secondary" size="sm" disabled={isSaving} onClick={() => void handleSaveClassifications()}>
                  Save Classifications
                </Button>
              </div>
            ) : null}
          </Card>

          {/* Variants */}
          <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
            <div className="space-y-1">
              <h2 className="type-h4 text-foreground">Variants ({product.variants.length})</h2>
              <p className="type-body-sm text-muted-foreground">
                Dimensions use millimetres (mm) and weight uses grams (g). Leave unknown measurements blank (never 0).
              </p>
            </div>
            {product.variants.length > 0 ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="py-2 pr-3 font-medium">SKU</th>
                      <th className="py-2 pr-3 font-medium">Name</th>
                      <th className="py-2 pr-3 font-medium">Color</th>
                      <th className="py-2 pr-3 font-medium">Dimensions (mm)</th>
                      <th className="py-2 pr-3 font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {product.variants.map((v) => (
                      <tr key={v.id} className="border-b border-border/50 last:border-0">
                        <td className="py-2 pr-3 font-mono text-foreground">{v.sku}</td>
                        <td className="py-2 pr-3 text-foreground">{v.variant_name}{v.is_default ? " (Default)" : ""}</td>
                        <td className="py-2 pr-3 text-muted-foreground">{v.color_name ?? "—"}</td>
                        <td className="py-2 pr-3 tabular-nums text-muted-foreground">
                          {v.width_mm ?? "—"} × {v.depth_mm ?? "—"} × {v.height_mm ?? "—"}
                        </td>
                        <td className="py-2 pr-3">
                          <Badge variant={v.is_active ? "success" : "neutral"}>{v.is_active ? "Active" : "Inactive"}</Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">No variants added yet.</p>
            )}

            {canManageVariants && canEditCurrentProduct ? (
              <div className="grid gap-3 rounded-xl border border-border bg-secondary/25 p-4 sm:grid-cols-2 lg:grid-cols-4">
                <Input id="var-sku" label="SKU" value={varSku} onChange={(e) => setVarSku(e.target.value)} error={varErrors.sku} />
                <Input id="var-name" label="Variant Name" value={varName} onChange={(e) => setVarName(e.target.value)} error={varErrors.variantName} />
                <Input id="var-color" label="Color Name" value={varColorName} onChange={(e) => setVarColorName(e.target.value)} />
                <Input id="var-hex" label="Color Hex (#RRGGBB)" value={varColorHex} onChange={(e) => setVarColorHex(e.target.value)} error={varErrors.colorHex} />
                <Input id="var-w" label="Width (mm)" type="number" min={1} value={varWidthMm} onChange={(e) => setVarWidthMm(e.target.value)} error={varErrors.widthMm} />
                <Input id="var-d" label="Depth (mm)" type="number" min={1} value={varDepthMm} onChange={(e) => setVarDepthMm(e.target.value)} error={varErrors.depthMm} />
                <Input id="var-h" label="Height (mm)" type="number" min={1} value={varHeightMm} onChange={(e) => setVarHeightMm(e.target.value)} error={varErrors.heightMm} />
                <Input id="var-wt" label="Weight (grams)" type="number" min={1} value={varWeightG} onChange={(e) => setVarWeightG(e.target.value)} error={varErrors.weightGrams} />
                <div className="flex items-center justify-between gap-3 sm:col-span-2 lg:col-span-4">
                  <label className="inline-flex items-center gap-2 text-xs text-foreground">
                    <input type="checkbox" checked={varDefault} onChange={(e) => setVarDefault(e.target.checked)} className="accent-primary" />
                    Set as active default variant
                  </label>
                  <Button variant="secondary" size="sm" disabled={varSaving} onClick={() => void handleAddVariant()}>
                    {varSaving ? "Adding…" : "Add Variant"}
                  </Button>
                </div>
              </div>
            ) : null}
          </Card>

          {/* Media Management (PART 13.6) */}
          <ProductMediaPanel
            productId={product.id}
            variants={product.variants}
            canManage={canManageMedia && canEditCurrentProduct}
            onMediaChanged={() => setRefreshTick((t) => t + 1)}
          />

          {/* Specifications, Pricing & Availability (PART 13.7) */}
          <ProductSpecsOffersPanel
            productId={product.id}
            categoryId={product.category_id}
            variants={product.variants}
            canEditSpecs={canManageAttrs && canEditCurrentProduct}
            canManageOffers={canManageOffers}
            onUpdated={() => setRefreshTick((t) => t + 1)}
          />

          {/* Publication Readiness & Future Module Summaries */}
          <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="type-h4 text-foreground">Publication Readiness</h2>
              <Badge variant={product.readiness.is_ready ? "success" : "warning"}>
                {product.readiness.is_ready ? "Ready to Publish" : "Blocked"}
              </Badge>
            </div>
            <p className="text-xs text-muted-foreground">
              Policy: {product.readiness.validation_policy_version} · Media: {product.media_count} · Attributes: {product.attribute_count} · Active Offers: {product.active_offer_count}
            </p>
            {product.readiness.blocking_issues.length > 0 ? (
              <ul className="space-y-1 rounded-xl border border-error/25 bg-error-surface p-3 text-xs text-error">
                {product.readiness.blocking_issues.map((issue) => (
                  <li key={issue.code}>• {issue.message}</li>
                ))}
              </ul>
            ) : null}
            {product.readiness.warnings.length > 0 ? (
              <ul className="space-y-1 rounded-xl border border-warning/25 bg-warning-surface p-3 text-xs text-warning">
                {product.readiness.warnings.map((w) => (
                  <li key={w.code}>• {w.message}</li>
                ))}
              </ul>
            ) : null}
            <div className="flex flex-wrap gap-2">
              {product.publication_status === "draft" && canPublish ? (
                <Button variant="primary" size="sm" disabled={isSaving || !product.readiness.is_ready} onClick={() => void handleLifecycle("publish")}>
                  Publish Product
                </Button>
              ) : null}
              {product.publication_status === "published" && canPublish ? (
                <Button variant="secondary" size="sm" disabled={isSaving} onClick={() => void handleLifecycle("unpublish")}>
                  Unpublish to Draft
                </Button>
              ) : null}
              {product.publication_status !== "archived" && canArchive ? (
                <Button variant="ghost" size="sm" disabled={isSaving} onClick={() => void handleLifecycle("archive")}>
                  Archive Product
                </Button>
              ) : null}
              {product.publication_status === "archived" && canArchive ? (
                <Button variant="secondary" size="sm" disabled={isSaving} onClick={() => void handleLifecycle("restore")}>
                  Restore to Draft
                </Button>
              ) : null}
            </div>
          </Card>
        </>
      ) : null}
    </div>
  );
}
