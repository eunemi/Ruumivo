"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Button, Card, Input } from "@/components/ui";
import {
  getValidParentOptions,
  normalizeCategorySlug,
  validateCategoryForm,
  type CategoryFormErrors,
} from "@/lib/admin/category-validation";
import {
  CATEGORY_DESCRIPTION_MAX_LENGTH,
  CATEGORY_NAME_MAX_LENGTH,
  CATEGORY_SLUG_MAX_LENGTH,
  type CategoryItem,
} from "@/types/categories";

export interface CategoryFormDialogProps {
  readonly mode: "create" | "edit";
  readonly editingCategory: CategoryItem | null;
  readonly defaultParentId: string | null;
  readonly allCategories: ReadonlyArray<CategoryItem>;
  readonly canArchive: boolean;
  readonly onClose: () => void;
  readonly onSaved: (saved: CategoryItem, message: string) => void;
}

export function CategoryFormDialog({
  mode,
  editingCategory,
  defaultParentId,
  allCategories,
  canArchive,
  onClose,
  onSaved,
}: CategoryFormDialogProps) {
  const containerRef = useRef<HTMLDivElement>(null);

  const initialName = editingCategory?.name ?? "";
  const initialSlug = editingCategory?.slug ?? "";
  const initialDesc = editingCategory?.description ?? "";
  const initialParent = editingCategory ? (editingCategory.parent_id ?? "") : (defaultParentId ?? "");
  const initialSort = String(editingCategory?.sort_order ?? 0);
  const initialActive = editingCategory ? editingCategory.is_active : true;

  const [name, setName] = useState(initialName);
  const [slug, setSlug] = useState(initialSlug);
  const [slugEditedManually, setSlugEditedManually] = useState(mode === "edit");
  const [description, setDescription] = useState(initialDesc);
  const [parentId, setParentId] = useState(initialParent);
  const [sortOrder, setSortOrder] = useState(initialSort);
  const [isActive, setIsActive] = useState(initialActive);

  const [fieldErrors, setFieldErrors] = useState<CategoryFormErrors>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const isDirty =
    name !== initialName ||
    slug !== initialSlug ||
    description !== initialDesc ||
    parentId !== initialParent ||
    sortOrder !== initialSort ||
    isActive !== initialActive;

  const parentOptions = useMemo(
    () => getValidParentOptions(allCategories, editingCategory),
    [allCategories, editingCategory],
  );

  const safeClose = () => {
    if (isSubmitting) return;
    if (isDirty && !window.confirm("Discard unsaved category changes?")) {
      return;
    }
    onClose();
  };

  useEffect(() => {
    containerRef.current?.querySelector<HTMLInputElement>("#cat-name")?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting) {
        if (!isDirty || window.confirm("Discard unsaved category changes?")) {
          onClose();
        }
        return;
      }
      if (event.key === "Tab" && containerRef.current) {
        const focusable = containerRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (!first || !last) return;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isDirty, isSubmitting, onClose]);

  const handleNameChange = (value: string) => {
    setName(value);
    setSubmitError(null);
    // Never silently rewrite an existing slug when editing a category name.
    if (mode === "create" && !slugEditedManually) {
      setSlug(normalizeCategorySlug(value));
    }
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);
    const errors = validateCategoryForm({ name, slug, description, sortOrder });
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }

    setIsSubmitting(true);
    try {
      const parsedSort = Number(sortOrder);
      if (mode === "create") {
        const res = await fetch("/api/admin/categories", {
          method: "POST",
          credentials: "same-origin",
          cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: name.trim(),
            slug: slug.trim(),
            description: description.trim() ? description.trim() : null,
            parent_id: parentId || null,
            sort_order: parsedSort,
            is_active: isActive,
          }),
        });
        const body = (await res.json().catch(() => ({}))) as CategoryItem & {
          error?: { code?: string; message?: string };
        };
        if (!res.ok) {
          setSubmitError(body.error?.message ?? "Unable to create category.");
          return;
        }
        onSaved(body, `Created "${body.name}".`);
        return;
      }

      if (!editingCategory) return;
      const patch: Record<string, unknown> = {
        expected_updated_at: editingCategory.updated_at,
      };
      if (name.trim() !== initialName) patch.name = name.trim();
      if (slug.trim() !== initialSlug) patch.slug = slug.trim();
      if (description !== initialDesc) {
        patch.description = description.trim() ? description.trim() : null;
      }
      if (parentId !== initialParent) patch.parent_id = parentId || null;
      if (parsedSort !== editingCategory.sort_order) patch.sort_order = parsedSort;
      if (isActive !== initialActive) patch.is_active = isActive;

      const res = await fetch(`/api/admin/categories/${editingCategory.id}`, {
        method: "PATCH",
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      const body = (await res.json().catch(() => ({}))) as CategoryItem & {
        error?: { code?: string; message?: string };
      };
      if (!res.ok) {
        setSubmitError(body.error?.message ?? "Unable to update category.");
        return;
      }
      onSaved(body, `Updated "${body.name}".`);
    } catch {
      setSubmitError("Network error while saving category. Your input has been preserved.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/45 p-4" role="presentation">
      <div
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="category-form-title"
        className="max-h-[92vh] w-full max-w-lg overflow-y-auto"
      >
        <Card padding="lg" elevation="md" className="bg-surface">
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div className="space-y-1">
              <h2 id="category-form-title" className="type-h3 text-foreground">
                {mode === "create"
                  ? defaultParentId
                    ? "Add Subcategory"
                    : "Add Category"
                  : `Edit "${editingCategory?.name ?? ""}"`}
              </h2>
              <p className="type-body-sm text-muted-foreground">
                Changes are validated transactionally by PostgreSQL before saving. Maximum depth is 3 levels.
              </p>
            </div>

            <Input
              id="cat-name"
              label="Category Name"
              value={name}
              maxLength={CATEGORY_NAME_MAX_LENGTH}
              onChange={(e) => handleNameChange(e.target.value)}
              error={fieldErrors.name}
              required
            />

            <div className="space-y-1.5">
              <Input
                id="cat-slug"
                label="URL Slug"
                value={slug}
                maxLength={CATEGORY_SLUG_MAX_LENGTH}
                onChange={(e) => {
                  setSlugEditedManually(true);
                  setSlug(e.target.value);
                  setSubmitError(null);
                }}
                error={fieldErrors.slug}
                placeholder="sofas-and-seating"
                required
              />
              <p className="text-xs text-muted-foreground">
                {mode === "edit"
                  ? "Slug does not auto-change on rename; edit explicitly only if safe."
                  : "Auto-previewed for ASCII names. Non-Latin names require an explicit ASCII slug."}
              </p>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="cat-parent" className="text-sm font-medium text-foreground">
                Parent Category
              </label>
              <select
                id="cat-parent"
                value={parentId}
                onChange={(e) => setParentId(e.target.value)}
                className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <option value="">None (Root Category — Level 1)</option>
                {parentOptions.map((opt) => (
                  <option key={opt.id} value={opt.id}>
                    {"— ".repeat(opt.depth - 1)}
                    {opt.name} (Level {opt.depth})
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="cat-desc" className="text-sm font-medium text-foreground">
                Description
              </label>
              <textarea
                id="cat-desc"
                rows={3}
                maxLength={CATEGORY_DESCRIPTION_MAX_LENGTH}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
              {fieldErrors.description ? (
                <p className="text-xs text-error">{fieldErrors.description}</p>
              ) : null}
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Input
                id="cat-sort"
                label="Display Order"
                type="number"
                min={0}
                max={1000000}
                step={1}
                value={sortOrder}
                onChange={(e) => setSortOrder(e.target.value)}
                className="tabular-nums"
                error={fieldErrors.sortOrder}
              />

              <div className="flex items-end pb-2">
                <label className="inline-flex items-center gap-2 text-sm text-foreground">
                  <input
                    type="checkbox"
                    checked={isActive}
                    disabled={mode === "edit" && initialActive && !canArchive}
                    onChange={(e) => setIsActive(e.target.checked)}
                    className="h-4 w-4 rounded border-border-strong accent-primary focus-visible:ring-2 focus-visible:ring-ring"
                  />
                  <span>Active (eligible for public nav)</span>
                </label>
              </div>
            </div>

            {submitError ? (
              <p role="alert" className="rounded-lg border border-error/30 bg-error-surface p-3 text-xs text-error">
                {submitError}
              </p>
            ) : null}

            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <Button type="button" variant="secondary" size="sm" onClick={safeClose} disabled={isSubmitting}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" size="sm" disabled={isSubmitting}>
                {isSubmitting ? "Saving..." : mode === "create" ? "Create Category" : "Save Changes"}
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </div>
  );
}
