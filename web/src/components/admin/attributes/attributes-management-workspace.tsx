"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Badge, Button, Card, Input } from "@/components/ui";
import { validateAttributeCode } from "@/lib/admin/attributes-offers-validation";
import { hasAdminPermission, type AdminMeResponse } from "@/types/admin";
import {
  ATTRIBUTE_DATA_TYPES,
  type AttributeDataType,
  type AttributeDefinition,
  type AttributeDefinitionListResponse,
  type AttributeScope,
} from "@/types/attributes-offers";

export function AttributesManagementWorkspace({ admin }: { readonly admin: AdminMeResponse }) {
  const canManage =
    hasAdminPermission(admin.permissions, "catalogue.attributes.manage") &&
    hasAdminPermission(admin.permissions, "catalogue.categories.update");

  const [items, setItems] = useState<ReadonlyArray<AttributeDefinition>>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [totalPages, setTotalPages] = useState(0);
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);
  const [feedback, setFeedback] = useState<{ readonly type: "success" | "error"; readonly text: string } | null>(null);

  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [dataType, setDataType] = useState<AttributeDataType>("text");
  const [scope, setScope] = useState<AttributeScope>("both");
  const [unit, setUnit] = useState("");
  const [optionsRaw, setOptionsRaw] = useState("");
  const [isFilterable, setIsFilterable] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      setIsLoading(true);
      try {
        const params = new URLSearchParams({ page: String(page), limit: "20" });
        if (search.trim()) params.set("search", search.trim());
        if (typeFilter) params.set("data_type", typeFilter);
        if (activeFilter) params.set("is_active", activeFilter);
        const res = await fetch(`/api/admin/attributes?${params.toString()}`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (res.ok) {
          const data = (await res.json()) as AttributeDefinitionListResponse;
          setItems(data.items);
          setTotal(data.total);
          setTotalPages(data.total_pages);
        } else {
          setFeedback({ type: "error", text: "Unable to load attribute definitions." });
        }
      } catch {
        if (!controller.signal.aborted) setFeedback({ type: "error", text: "Network error loading attributes." });
      } finally {
        if (!controller.signal.aborted) setIsLoading(false);
      }
    })();
    return () => controller.abort();
  }, [page, search, typeFilter, activeFilter, refreshTick]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    const codeErr = validateAttributeCode(code);
    if (codeErr) {
      setFeedback({ type: "error", text: codeErr });
      return;
    }
    if (name.trim().length < 2) {
      setFeedback({ type: "error", text: "Attribute name must be at least 2 characters." });
      return;
    }
    const allowed_options =
      dataType === "enum" || dataType === "multi_enum"
        ? optionsRaw.split(",").map((s) => s.trim()).filter(Boolean)
        : null;
    if ((dataType === "enum" || dataType === "multi_enum") && (!allowed_options || allowed_options.length === 0)) {
      setFeedback({ type: "error", text: "Provide comma-separated allowed options for enum attributes." });
      return;
    }
    setIsSaving(true);
    setFeedback(null);
    try {
      const res = await fetch("/api/admin/attributes", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: code.trim(),
          name: name.trim(),
          data_type: dataType,
          scope,
          unit: unit.trim() || null,
          allowed_options,
          is_filterable: isFilterable,
        }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setFeedback({ type: "error", text: body.error?.message ?? "Failed to create attribute." });
        return;
      }
      setCode("");
      setName("");
      setUnit("");
      setOptionsRaw("");
      setFeedback({ type: "success", text: "Attribute definition created." });
      setRefreshTick((t) => t + 1);
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleActive(attr: AttributeDefinition) {
    setFeedback(null);
    const res = await fetch(`/api/admin/attributes/${attr.id}`, {
      method: "PATCH",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_active: !attr.is_active }),
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      setFeedback({ type: "error", text: body.error?.message ?? "Could not update attribute." });
      return;
    }
    setFeedback({ type: "success", text: `${attr.name} ${attr.is_active ? "deactivated" : "activated"}.` });
    setRefreshTick((t) => t + 1);
  }

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="type-h2 text-foreground">Product Attributes</h1>
        <p className="type-body-sm text-muted-foreground">
          Configure typed, reusable specifications ({total} definitions). Unknown values remain null; data types are immutable after creation.
        </p>
      </div>

      {feedback ? (
        <div role={feedback.type === "error" ? "alert" : "status"} className={`rounded-lg border px-3 py-2 text-xs ${feedback.type === "error" ? "border-error/30 bg-error-surface text-error" : "border-success/30 bg-success-surface text-success"}`}>
          {feedback.text}
        </div>
      ) : null}

      {canManage ? (
        <Card padding="lg" elevation="sm" className="bg-surface">
          <form onSubmit={(e) => void handleCreate(e)} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <h2 className="type-h4 text-foreground sm:col-span-2 lg:col-span-3">New Attribute Definition</h2>
            <Input id="attr-code" label="Attribute Key (snake_case)" value={code} onChange={(e) => setCode(e.target.value)} />
            <Input id="attr-name" label="Display Name" value={name} onChange={(e) => setName(e.target.value)} />
            <Input id="attr-unit" label="Unit (optional, e.g. kg, W, K)" value={unit} onChange={(e) => setUnit(e.target.value)} />
            <div className="space-y-1">
              <label htmlFor="attr-type" className="block text-sm font-medium text-foreground">Data Type</label>
              <select id="attr-type" value={dataType} onChange={(e) => setDataType(e.target.value as AttributeDataType)} className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
                {ATTRIBUTE_DATA_TYPES.map((dt) => <option key={dt} value={dt}>{dt}</option>)}
              </select>
            </div>
            <div className="space-y-1">
              <label htmlFor="attr-scope" className="block text-sm font-medium text-foreground">Scope</label>
              <select id="attr-scope" value={scope} onChange={(e) => setScope(e.target.value as AttributeScope)} className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
                <option value="both">Product & Variant</option>
                <option value="product">Product Only</option>
                <option value="variant">Variant Only</option>
              </select>
            </div>
            {(dataType === "enum" || dataType === "multi_enum") ? (
              <Input id="attr-options" label="Allowed Options (comma-separated)" value={optionsRaw} onChange={(e) => setOptionsRaw(e.target.value)} />
            ) : null}
            <div className="flex items-center justify-between sm:col-span-2 lg:col-span-3">
              <label className="inline-flex items-center gap-2 text-xs text-foreground">
                <input type="checkbox" checked={isFilterable} onChange={(e) => setIsFilterable(e.target.checked)} className="accent-primary" />
                Eligible for catalogue filtering
              </label>
              <Button type="submit" variant="primary" size="sm" disabled={isSaving}>
                {isSaving ? "Creating…" : "Create Attribute"}
              </Button>
            </div>
          </form>
        </Card>
      ) : null}

      <Card padding="md" elevation="sm" className="flex flex-col gap-3 bg-surface sm:flex-row">
        <input type="search" aria-label="Search attributes" placeholder="Search by name or key…" value={search} onChange={(e) => { setPage(1); setSearch(e.target.value); }} className="flex-1 rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground" />
        <select aria-label="Filter by data type" value={typeFilter} onChange={(e) => { setPage(1); setTypeFilter(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All Data Types</option>
          {ATTRIBUTE_DATA_TYPES.map((dt) => <option key={dt} value={dt}>{dt}</option>)}
        </select>
        <select aria-label="Filter by active state" value={activeFilter} onChange={(e) => { setPage(1); setActiveFilter(e.target.value); }} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
          <option value="">All States</option>
          <option value="true">Active</option>
          <option value="false">Inactive</option>
        </select>
      </Card>

      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading attributes…</p>
      ) : items.length === 0 ? (
        <Card padding="lg" elevation="sm" className="bg-surface text-sm text-muted-foreground">No attribute definitions found.</Card>
      ) : (
        <Card padding="md" elevation="sm" className="overflow-x-auto bg-surface">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead>
              <tr className="border-b border-border text-muted-foreground">
                <th className="py-2 pr-3 font-medium">Key</th>
                <th className="py-2 pr-3 font-medium">Name</th>
                <th className="py-2 pr-3 font-medium">Type</th>
                <th className="py-2 pr-3 font-medium">Scope</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((attr) => (
                <tr key={attr.id} className="border-b border-border/50 last:border-0">
                  <td className="py-2.5 pr-3 font-mono text-foreground">{attr.code}</td>
                  <td className="py-2.5 pr-3 text-foreground">{attr.name}{attr.unit ? ` (${attr.unit})` : ""}</td>
                  <td className="py-2.5 pr-3 text-muted-foreground">{attr.data_type}</td>
                  <td className="py-2.5 pr-3 text-muted-foreground">{attr.scope}</td>
                  <td className="py-2.5 pr-3"><Badge variant={attr.is_active ? "success" : "neutral"}>{attr.is_active ? "Active" : "Inactive"}</Badge></td>
                  <td className="py-2.5">
                    {canManage ? (
                      <Button variant="ghost" size="sm" onClick={() => void handleToggleActive(attr)}>
                        {attr.is_active ? "Deactivate" : "Activate"}
                      </Button>
                    ) : (
                      <span className="text-muted-foreground">Read-only</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      {totalPages > 1 ? (
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
          <span>Page {page} of {totalPages}</span>
          <Button variant="secondary" size="sm" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      ) : null}
    </div>
  );
}
