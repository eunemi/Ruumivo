"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Badge, Button, Card, Input } from "@/components/ui";
import { getVerificationBadgeMeta, validateCountryCode, validateLogoFile } from "@/lib/admin/brands-retailers-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type { BrandItem } from "@/types/brands-retailers";

export function BrandEditorForm({ mode, admin, brandId }: { readonly mode: "create" | "edit"; readonly admin: AdminMeResponse; readonly brandId?: string }) {
  const router = useRouter();
  const canManage = hasAdminPermission(admin.permissions, "catalogue.brands.manage");
  const canMedia = hasAdminPermission(admin.permissions, "catalogue.media.manage");

  const [brand, setBrand] = useState<BrandItem | null>(null);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [countryCode, setCountryCode] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  const [products, setProducts] = useState<ReadonlyArray<{ readonly id: string; readonly name: string; readonly publication_status: string }>>([]);
  const [feedback, setFeedback] = useState<{ readonly type: "success" | "error"; readonly text: string } | null>(null);
  const [isLoading, setIsLoading] = useState(mode === "edit");
  const [isSaving, setIsSaving] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const logoRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (mode !== "edit" || !brandId) return;
    const controller = new AbortController();
    void (async () => {
      try {
        const [bRes, pRes] = await Promise.all([
          fetch(`/api/admin/brands/${brandId}`, { credentials: "same-origin", cache: "no-store", signal: controller.signal }),
          fetch(`/api/admin/brands/${brandId}/products`, { credentials: "same-origin", cache: "no-store", signal: controller.signal }),
        ]);
        if (controller.signal.aborted) return;
        if (bRes.ok) {
          const data = (await bRes.json()) as BrandItem;
          setBrand(data);
          setName(data.name);
          setSlug(data.slug);
          setDescription(data.description ?? "");
          setWebsiteUrl(data.website_url ?? "");
          setCountryCode(data.country_code ?? "");
          setSourceRef(data.source_reference ?? "");
        } else {
          setFeedback({ type: "error", text: "Brand not found." });
        }
        if (pRes.ok) setProducts((await pRes.json()) as typeof products);
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [mode, brandId, refreshTick]);

  async function handleSave(e: FormEvent) {
    e.preventDefault();
    const ccErr = validateCountryCode(countryCode);
    if (ccErr) { setFeedback({ type: "error", text: ccErr }); return; }
    setIsSaving(true);
    setFeedback(null);
    const payload = {
      name: name.trim(),
      slug: slug.trim() || undefined,
      description: description.trim() || null,
      website_url: websiteUrl.trim() || null,
      country_code: countryCode.trim().toUpperCase() || null,
      source_reference: sourceRef.trim() || null,
      ...(mode === "edit" && brand ? { expected_updated_at: brand.updated_at } : {}),
    };
    try {
      const res = await fetch(mode === "create" ? "/api/admin/brands" : `/api/admin/brands/${brandId}`, {
        method: mode === "create" ? "POST" : "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Save failed." });
        return;
      }
      const saved = (await res.json()) as BrandItem;
      if (mode === "create") {
        router.push(`/admin/brands/${saved.id}`);
        return;
      }
      setBrand(saved);
      setFeedback({ type: "success", text: "Brand saved." });
    } finally {
      setIsSaving(false);
    }
  }

  async function handleLifecycle(action: "archive" | "restore") {
    if (!brand) return;
    setFeedback(null);
    const res = await fetch(`/api/admin/brands/${brand.id}/${action}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_updated_at: brand.updated_at }),
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      setFeedback({ type: "error", text: body.error?.message ?? "Lifecycle action failed." });
      return;
    }
    setBrand((await res.json()) as BrandItem);
    setFeedback({ type: "success", text: action === "archive" ? "Brand deactivated." : "Brand restored." });
  }

  async function handleLogoUpload(file: File | undefined) {
    if (!file || !brandId) return;
    const err = validateLogoFile(file);
    if (err) { setFeedback({ type: "error", text: err }); return; }
    const fd = new FormData();
    fd.append("file", file);
    fd.append("alt_text", `${name || "Brand"} logo`);
    const res = await fetch(`/api/admin/brands/${brandId}/logo`, { method: "POST", credentials: "same-origin", body: fd });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      setFeedback({ type: "error", text: body.error?.message ?? "Logo upload failed; existing logo preserved." });
      return;
    }
    setRefreshTick((t) => t + 1);
    setFeedback({ type: "success", text: "Brand logo uploaded (rights pending verification)." });
  }

  if (isLoading) return <p className="text-sm text-muted-foreground">Loading brand…</p>;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h1 className="type-h2 text-foreground">{mode === "create" ? "New Brand" : brand?.name ?? "Brand"}</h1>
          {brand ? <Badge variant={getVerificationBadgeMeta(brand.verification_status).variant}>{getVerificationBadgeMeta(brand.verification_status).label}</Badge> : null}
        </div>
        <Link href="/admin/brands" className="text-sm text-primary underline-offset-4 hover:underline">Back to Brands</Link>
      </div>

      {feedback ? (
        <p role={feedback.type === "error" ? "alert" : "status"} className={`rounded-lg border px-3 py-2 text-xs ${feedback.type === "error" ? "border-error/30 bg-error-surface text-error" : "border-success/30 bg-success-surface text-success"}`}>{feedback.text}</p>
      ) : null}

      <Card padding="lg" elevation="sm" className="bg-surface">
        <form onSubmit={(e) => void handleSave(e)} className="grid gap-3 sm:grid-cols-2">
          <Input id="brand-name" label="Brand Name" value={name} disabled={!canManage} onChange={(e) => setName(e.target.value)} />
          <Input id="brand-slug" label="Slug (optional on create)" value={slug} disabled={!canManage} onChange={(e) => setSlug(e.target.value)} />
          <Input id="brand-url" label="Official Website (HTTPS)" value={websiteUrl} disabled={!canManage} onChange={(e) => setWebsiteUrl(e.target.value)} />
          <Input id="brand-cc" label="Country Code (ISO Alpha-2, e.g. IN)" value={countryCode} disabled={!canManage} onChange={(e) => setCountryCode(e.target.value)} />
          <Input id="brand-src" label="Source / Verification Reference" value={sourceRef} disabled={!canManage} onChange={(e) => setSourceRef(e.target.value)} />
          <div className="space-y-1 sm:col-span-2">
            <label htmlFor="brand-desc" className="block text-sm font-medium text-foreground">Description</label>
            <textarea id="brand-desc" rows={3} value={description} disabled={!canManage} onChange={(e) => setDescription(e.target.value)} className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground" />
          </div>
          {canManage ? (
            <div className="flex flex-wrap gap-2 sm:col-span-2">
              <Button type="submit" variant="primary" size="sm" disabled={isSaving}>{isSaving ? "Saving…" : "Save Brand"}</Button>
              {brand?.is_active ? <Button type="button" variant="ghost" size="sm" onClick={() => void handleLifecycle("archive")}>Deactivate</Button> : null}
              {brand && !brand.is_active ? <Button type="button" variant="secondary" size="sm" onClick={() => void handleLifecycle("restore")}>Restore</Button> : null}
            </div>
          ) : null}
        </form>
      </Card>

      {mode === "edit" && brand ? (
        <>
          <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
            <h2 className="type-h4 text-foreground">Logo Management</h2>
            {brand.logo_url ? (
              /* eslint-disable-next-line @next/next/no-img-element -- signed URL bypasses shared Next.js image cache */
              <img src={brand.logo_url} alt={`${brand.name} logo`} className="h-20 w-auto rounded border border-border object-contain p-1" />
            ) : <p className="text-xs text-muted-foreground">No logo uploaded.</p>}
            {canManage && canMedia ? (
              <div>
                <input ref={logoRef} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" aria-label="Upload brand logo" onChange={(e) => void handleLogoUpload(e.target.files?.[0])} />
                <Button variant="secondary" size="sm" onClick={() => logoRef.current?.click()}>Upload / Replace Logo (max 5 MB)</Button>
              </div>
            ) : null}
          </Card>

          <Card padding="lg" elevation="sm" className="space-y-2 bg-surface">
            <h2 className="type-h4 text-foreground">Associated Products ({products.length})</h2>
            {products.length === 0 ? <p className="text-xs text-muted-foreground">No products linked to this brand yet.</p> : (
              <ul className="space-y-1 text-xs">
                {products.map((p) => (
                  <li key={p.id}><Link href={`/admin/products/${p.id}/edit`} className="text-primary underline-offset-4 hover:underline">{p.name}</Link> ({p.publication_status})</li>
                ))}
              </ul>
            )}
          </Card>
        </>
      ) : null}
    </div>
  );
}
