"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Badge, Button, Card, Input } from "@/components/ui";
import { getVerificationBadgeMeta, validateCountryCode, validateHostnameInput, validateLogoFile } from "@/lib/admin/brands-retailers-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import type { RetailerDomainItem, RetailerItem } from "@/types/brands-retailers";

export function RetailerEditorForm({ mode, admin, retailerId }: { readonly mode: "create" | "edit"; readonly admin: AdminMeResponse; readonly retailerId?: string }) {
  const router = useRouter();
  const canManage = hasAdminPermission(admin.permissions, "catalogue.retailers.manage");
  const canMedia = hasAdminPermission(admin.permissions, "catalogue.media.manage");

  const [retailer, setRetailer] = useState<RetailerItem | null>(null);
  const [domains, setDomains] = useState<ReadonlyArray<RetailerDomainItem>>([]);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [countryCode, setCountryCode] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  const [newHost, setNewHost] = useState("");
  const [allowSubdomains, setAllowSubdomains] = useState(false);
  const [feedback, setFeedback] = useState<{ readonly type: "success" | "error"; readonly text: string } | null>(null);
  const [isLoading, setIsLoading] = useState(mode === "edit");
  const [isSaving, setIsSaving] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const logoRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (mode !== "edit" || !retailerId) return;
    const controller = new AbortController();
    void (async () => {
      try {
        const [rRes, dRes] = await Promise.all([
          fetch(`/api/admin/retailers/${retailerId}`, { credentials: "same-origin", cache: "no-store", signal: controller.signal }),
          fetch(`/api/admin/retailers/${retailerId}/domains`, { credentials: "same-origin", cache: "no-store", signal: controller.signal }),
        ]);
        if (controller.signal.aborted) return;
        if (rRes.ok) {
          const data = (await rRes.json()) as RetailerItem;
          setRetailer(data);
          setName(data.name);
          setSlug(data.slug);
          setDescription(data.description ?? "");
          setWebsiteUrl(data.website_url ?? "");
          setCountryCode(data.country_code ?? "");
          setSourceRef(data.source_reference ?? "");
        } else {
          setFeedback({ type: "error", text: "Retailer not found." });
        }
        if (dRes.ok) setDomains((await dRes.json()) as ReadonlyArray<RetailerDomainItem>);
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [mode, retailerId, refreshTick]);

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
      ...(mode === "edit" && retailer ? { expected_updated_at: retailer.updated_at } : {}),
    };
    try {
      const res = await fetch(mode === "create" ? "/api/admin/retailers" : `/api/admin/retailers/${retailerId}`, {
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
      const saved = (await res.json()) as RetailerItem;
      if (mode === "create") {
        router.push(`/admin/retailers/${saved.id}`);
        return;
      }
      setRetailer(saved);
      setFeedback({ type: "success", text: "Retailer saved." });
    } finally {
      setIsSaving(false);
    }
  }

  async function handleAddDomain() {
    if (!retailerId) return;
    const hErr = validateHostnameInput(newHost);
    if (hErr) { setFeedback({ type: "error", text: hErr }); return; }
    setFeedback(null);
    const res = await fetch(`/api/admin/retailers/${retailerId}/domains`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ hostname: newHost.trim(), allow_subdomains: allowSubdomains }),
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      setFeedback({ type: "error", text: body.error?.message ?? "Could not add domain." });
      return;
    }
    setNewHost("");
    setAllowSubdomains(false);
    setRefreshTick((t) => t + 1);
    setFeedback({ type: "success", text: "Domain added (pending_review, inactive until approved)." });
  }

  async function handleRevokeDomain(domainId: string) {
    if (!retailerId) return;
    const res = await fetch(`/api/admin/retailers/${retailerId}/domains/${domainId}`, {
      method: "PATCH",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "revoke" }),
    });
    if (!res.ok) {
      setFeedback({ type: "error", text: "Could not revoke domain." });
      return;
    }
    setRefreshTick((t) => t + 1);
    setFeedback({ type: "success", text: "Domain revoked." });
  }

  async function handleLifecycle(action: "archive" | "restore") {
    if (!retailer) return;
    const res = await fetch(`/api/admin/retailers/${retailer.id}/${action}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_updated_at: retailer.updated_at }),
    });
    if (!res.ok) {
      setFeedback({ type: "error", text: "Lifecycle update failed." });
      return;
    }
    setRetailer((await res.json()) as RetailerItem);
    setFeedback({ type: "success", text: action === "archive" ? "Retailer deactivated." : "Retailer restored (offers stay unchanged)." });
  }

  async function handleLogoUpload(file: File | undefined) {
    if (!file || !retailerId) return;
    const err = validateLogoFile(file);
    if (err) { setFeedback({ type: "error", text: err }); return; }
    const fd = new FormData();
    fd.append("file", file);
    fd.append("alt_text", `${name || "Retailer"} logo`);
    const res = await fetch(`/api/admin/retailers/${retailerId}/logo`, { method: "POST", credentials: "same-origin", body: fd });
    if (!res.ok) {
      setFeedback({ type: "error", text: "Logo upload failed; existing logo preserved." });
      return;
    }
    setRefreshTick((t) => t + 1);
    setFeedback({ type: "success", text: "Retailer logo uploaded (rights pending verification)." });
  }

  if (isLoading) return <p className="text-sm text-muted-foreground">Loading retailer…</p>;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h1 className="type-h2 text-foreground">{mode === "create" ? "New Retailer" : retailer?.name ?? "Retailer"}</h1>
          {retailer ? <Badge variant={getVerificationBadgeMeta(retailer.verification_status).variant}>{getVerificationBadgeMeta(retailer.verification_status).label}</Badge> : null}
        </div>
        <Link href="/admin/retailers" className="text-sm text-primary underline-offset-4 hover:underline">Back to Retailers</Link>
      </div>

      {feedback ? (
        <p role={feedback.type === "error" ? "alert" : "status"} className={`rounded-lg border px-3 py-2 text-xs ${feedback.type === "error" ? "border-error/30 bg-error-surface text-error" : "border-success/30 bg-success-surface text-success"}`}>{feedback.text}</p>
      ) : null}

      <Card padding="lg" elevation="sm" className="bg-surface">
        <form onSubmit={(e) => void handleSave(e)} className="grid gap-3 sm:grid-cols-2">
          <Input id="ret-name" label="Retailer Name" value={name} disabled={!canManage} onChange={(e) => setName(e.target.value)} />
          <Input id="ret-slug" label="Slug (optional on create)" value={slug} disabled={!canManage} onChange={(e) => setSlug(e.target.value)} />
          <Input id="ret-url" label="Official Website (HTTPS)" value={websiteUrl} disabled={!canManage} onChange={(e) => setWebsiteUrl(e.target.value)} />
          <Input id="ret-cc" label="Country Code (ISO Alpha-2)" value={countryCode} disabled={!canManage} onChange={(e) => setCountryCode(e.target.value)} />
          <Input id="ret-src" label="Verification Evidence Reference" value={sourceRef} disabled={!canManage} onChange={(e) => setSourceRef(e.target.value)} />
          <div className="space-y-1 sm:col-span-2">
            <label htmlFor="ret-desc" className="block text-sm font-medium text-foreground">Description</label>
            <textarea id="ret-desc" rows={3} value={description} disabled={!canManage} onChange={(e) => setDescription(e.target.value)} className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground" />
          </div>
          {canManage ? (
            <div className="flex flex-wrap gap-2 sm:col-span-2">
              <Button type="submit" variant="primary" size="sm" disabled={isSaving}>{isSaving ? "Saving…" : "Save Retailer"}</Button>
              {retailer?.is_active ? <Button type="button" variant="ghost" size="sm" onClick={() => void handleLifecycle("archive")}>Deactivate</Button> : null}
              {retailer && !retailer.is_active ? <Button type="button" variant="secondary" size="sm" onClick={() => void handleLifecycle("restore")}>Restore</Button> : null}
            </div>
          ) : null}
        </form>
      </Card>

      {mode === "edit" && retailer ? (
        <>
          <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
            <h2 className="type-h4 text-foreground">Approved Destination Domains ({domains.length})</h2>
            <p className="rounded-lg border border-warning/30 bg-warning-surface px-3 py-2 text-xs text-warning">
              New domains start <strong>pending_review</strong> and inactive. Domain approval stays disabled until <code>catalogue.retailers.approve_domains</code> permission is approved.
            </p>
            {domains.length > 0 ? (
              <ul className="space-y-2 text-xs">
                {domains.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-border p-2">
                    <div>
                      <span className="font-mono text-foreground">{d.hostname}</span>
                      <span className="ml-2 text-muted-foreground">{d.allow_subdomains ? "(subdomains allowed)" : "(exact match)"}</span>
                      <Badge variant={getVerificationBadgeMeta(d.verification_status).variant} className="ml-2">{d.verification_status}</Badge>
                    </div>
                    {canManage && d.verification_status !== "revoked" ? (
                      <Button variant="ghost" size="sm" onClick={() => void handleRevokeDomain(d.id)}>Revoke</Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : <p className="text-xs text-muted-foreground">No destination domains registered.</p>}

            {canManage ? (
              <div className="flex flex-wrap items-end gap-3 pt-2">
                <div className="min-w-[240px] flex-1">
                  <Input id="dom-host" label="Add Hostname (FQDN)" value={newHost} onChange={(e) => setNewHost(e.target.value)} />
                </div>
                <label className="inline-flex items-center gap-2 pb-2 text-xs text-foreground">
                  <input type="checkbox" checked={allowSubdomains} onChange={(e) => setAllowSubdomains(e.target.checked)} className="accent-primary" />
                  Allow subdomains
                </label>
                <Button variant="secondary" size="sm" onClick={() => void handleAddDomain()}>Submit Domain</Button>
              </div>
            ) : null}
          </Card>

          <Card padding="lg" elevation="sm" className="space-y-3 bg-surface">
            <h2 className="type-h4 text-foreground">Logo Management</h2>
            {retailer.logo_url ? (
              /* eslint-disable-next-line @next/next/no-img-element -- signed URL bypasses shared Next.js image cache */
              <img src={retailer.logo_url} alt={`${retailer.name} logo`} className="h-20 w-auto rounded border border-border object-contain p-1" />
            ) : <p className="text-xs text-muted-foreground">No logo uploaded.</p>}
            {canManage && canMedia ? (
              <div>
                <input ref={logoRef} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" aria-label="Upload retailer logo" onChange={(e) => void handleLogoUpload(e.target.files?.[0])} />
                <Button variant="secondary" size="sm" onClick={() => logoRef.current?.click()}>Upload / Replace Logo (max 5 MB)</Button>
              </div>
            ) : null}
          </Card>
        </>
      ) : null}
    </div>
  );
}
