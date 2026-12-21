"""Offline security, parser, validation, worker recovery, API & benchmark tests (PART 13.11)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import time
import unittest
from uuid import UUID, uuid4
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.jobs.registry import TASK_REGISTRY
from app.schemas.imports import (
    TEMPLATE_VERSION,
    ImportLimits,
    ImportReportResponse,
    ImportRowPreviewItem,
    neutralize_csv_formula_cell,
)
from app.services.import_parser import (
    ImportFileSecurityError,
    generate_csv_template,
    generate_xlsx_template,
    parse_csv_bytes,
    parse_import_upload,
    parse_xlsx_bytes,
)
from app.services.import_validator import (
    CatalogueImportValidationService,
    CatalogueReferenceSnapshot,
    auto_map_headers,
)
from app.services.imports import (
    UncertainCommitError,
    build_csv_error_report,
    execute_validated_import_batches,
    is_import_eligible_for_retention_purge,
)
from app.services.retailer_urls import ApprovedRetailerDomain


def _refs() -> CatalogueReferenceSnapshot:
    cat_root = str(uuid4())
    cat_sofas = str(uuid4())
    cat_hidden = str(uuid4())
    brand_ok = str(uuid4())
    ret_ok = str(uuid4())
    style_ok = str(uuid4())
    prod_existing = str(uuid4())
    var_existing = str(uuid4())
    return CatalogueReferenceSnapshot(
        categories_by_id={
            cat_root: {"id": cat_root, "slug": "seating", "parent_id": None, "is_active": True},
            cat_sofas: {"id": cat_sofas, "slug": "sofas", "parent_id": cat_root, "is_active": True},
            cat_hidden: {"id": cat_hidden, "slug": "hidden-cat", "parent_id": None, "is_active": False},
        },
        categories_by_slug={
            "seating": {"id": cat_root, "slug": "seating", "parent_id": None, "is_active": True},
            "sofas": {"id": cat_sofas, "slug": "sofas", "parent_id": cat_root, "is_active": True},
            "hidden-cat": {"id": cat_hidden, "slug": "hidden-cat", "parent_id": None, "is_active": False},
        },
        brands_by_slug={"kora": {"id": brand_ok, "slug": "kora", "is_active": True}},
        styles_by_slug={"minimalist": {"id": style_ok, "slug": "minimalist", "is_active": True}},
        retailers_by_slug={"shop-in": {"id": ret_ok, "slug": "shop-in", "is_active": True}},
        domains_by_retailer_id={
            ret_ok: [ApprovedRetailerDomain("shop.example.com", False, "verified", True)],
        },
        products_by_slug={"existing-sofa": {"id": prod_existing, "slug": "existing-sofa", "updated_at": "2026-12-01T00:00:00Z"}},
        variants_by_sku={"EX-001": {"id": var_existing, "sku": "EX-001", "product_id": prod_existing, "updated_at": "2026-12-01T00:00:00Z"}},
        offers_by_key={("shop-in", "EXT-OLD"): {"id": str(uuid4()), "updated_at": "2026-12-01T00:00:00Z"}},
        attr_defs_by_code={
            "frame_material": {"code": "frame_material", "data_type": "enum", "allowed_options": ["solid_oak", "teak"], "is_active": True},
            "seating_capacity": {"code": "seating_capacity", "data_type": "integer", "is_active": True},
        },
    )


class _FakeHooks:
    def __init__(self, *, allow_perms: bool = True, fail_products: set[str] | None = None, uncertain_on_slug: str | None = None) -> None:
        self.allow_perms = allow_perms
        self.fail_products = fail_products or set()
        self.uncertain_on_slug = uncertain_on_slug
        self.applied: list[tuple[str, dict[str, object]]] = []
        self.audits: list[str] = []

    def has_permissions(self, _actor: UUID, _perms: list[str]) -> bool:
        return self.allow_perms

    def load_references(self) -> CatalogueReferenceSnapshot:
        return _refs()

    def apply_row(self, *, actor_user_id: UUID, import_mode: str, row_type: str, normalized_payload: dict[str, object], resource_id: UUID | None) -> tuple[str, UUID]:
        _ = actor_user_id, import_mode, resource_id
        if self.uncertain_on_slug and normalized_payload.get("slug") == self.uncertain_on_slug:
            raise UncertainCommitError("timeout after commit")
        if row_type == "products" and str(normalized_payload.get("slug") or "") in self.fail_products:
            raise RuntimeError("simulated db error")
        self.applied.append((row_type, dict(normalized_payload)))
        return "created", uuid4()

    def record_audit(self, _actor: UUID, action: str, _job_id: UUID, _summary: dict[str, object]) -> None:
        self.audits.append(action)


class BulkImportTests(unittest.TestCase):
    def test_templates_roundtrip_and_security_rejections(self) -> None:
        # CSV & multi-sheet XLSX templates round-trip through our own hardened parser.
        csv_tpl = generate_csv_template("products")
        parsed_csv = parse_csv_bytes(csv_tpl)
        self.assertEqual(len(parsed_csv.sheets[0].rows), 1)

        xlsx_tpl = generate_xlsx_template("workbook")
        parsed_xlsx = parse_xlsx_bytes(xlsx_tpl)
        sheet_names = [s.sheet_name for s in parsed_xlsx.sheets]
        self.assertEqual(sheet_names, ["Products", "Variants", "Attributes", "Offers"])

        # Unicode + quoted CSV + BOM.
        uni = '\ufeffslug,name,category_slug\n"charpai-1","Charpai, Teak & Cane",sofas\n'.encode("utf-8")
        p_uni = parse_csv_bytes(uni)
        self.assertEqual(p_uni.sheets[0].rows[0][1]["name"], "Charpai, Teak & Cane")

        # Reject formula injection in CSV.
        with self.assertRaises(ImportFileSecurityError):
            parse_csv_bytes(b"slug,name,category_slug\nbad,=CMD|'/C calc'!A0,sofas\n")

        # Reject legacy .xls & executables & path traversal.
        with self.assertRaises(ImportFileSecurityError):
            parse_import_upload("legacy.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
        with self.assertRaises(ImportFileSecurityError):
            parse_import_upload("bad.xlsm", b"PK\x03\x04")
        with self.assertRaises(ImportFileSecurityError):
            parse_import_upload("../evil.csv", b"a,b\n1,2\n")

        # Reject XLSX macro / external link / DTD / formula cell.
        macro_buf = io.BytesIO()
        with zipfile.ZipFile(macro_buf, "w") as zf:
            zf.writestr("[Content_Types].xml", "<Types/>")
            zf.writestr("xl/workbook.xml", "<workbook/>")
            zf.writestr("xl/vbaProject.bin", b"macro")
        with self.assertRaises(ImportFileSecurityError):
            parse_xlsx_bytes(macro_buf.getvalue())

        dtd_buf = io.BytesIO()
        with zipfile.ZipFile(dtd_buf, "w") as zf:
            zf.writestr("[Content_Types].xml", '<!DOCTYPE x [<!ENTITY a "1">]><Types/>')
            zf.writestr("xl/workbook.xml", "<workbook/>")
        with self.assertRaises(ImportFileSecurityError):
            parse_xlsx_bytes(dtd_buf.getvalue())

        formula_buf = io.BytesIO()
        with zipfile.ZipFile(formula_buf, "w") as zf:
            zf.writestr("[Content_Types].xml", "<Types/>")
            zf.writestr(
                "xl/workbook.xml",
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Products" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>',
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                '<row r="1"><c r="A1" t="inlineStr"><is><t>slug</t></is></c></row>'
                '<row r="2"><c r="A2"><f>1+1</f><v>2</v></c></row></sheetData></worksheet>',
            )
        with self.assertRaises(ImportFileSecurityError):
            parse_xlsx_bytes(formula_buf.getvalue())

        # Formula neutralization in exported CSV error reports.
        self.assertEqual(neutralize_csv_formula_cell("=1+1"), "'=1+1")
        self.assertEqual(neutralize_csv_formula_cell("@cmd"), "'@cmd")
        rep = ImportReportResponse(
            import_job_id=uuid4(),
            source_filename="=evil.csv",
            import_type="products",
            import_mode="CREATE_ONLY",
            template_version=TEMPLATE_VERSION,
            status="validation_failed",
            created_at=datetime.now(timezone.utc),
            total_rows=1,
            created_count=0,
            updated_count=0,
            skipped_rows=0,
            failed_rows=1,
            error_count=1,
            errors=[
                ImportRowPreviewItem(
                    id=uuid4(), sheet_name="data", row_number=2,
                    normalized_payload={}, validation_status="invalid",
                    execution_status="pending", error_codes=["BAD"], error_messages=["+HYPERLINK()"],
                )
            ],
        )
        exported = build_csv_error_report(rep).decode("utf-8-sig")
        self.assertIn("'=evil.csv", exported)
        self.assertIn("'+HYPERLINK()", exported)

    def test_validation_modes_cross_sheet_refs_and_arbitrary_mapping_rejection(self) -> None:
        refs = _refs()
        wb = generate_xlsx_template("workbook")
        parsed = parse_xlsx_bytes(wb)

        # Reject arbitrary DB column mappings.
        with self.assertRaises(ValueError):
            CatalogueImportValidationService.validate_mapping(
                import_type="workbook",
                parsed=parsed,
                mapping_config={"Products": {"slug": "is_superuser"}},
            )

        # Validate rich cross-sheet CSV-like scenario including invalid refs & duplicate SKU.
        csv_bytes = (
            "slug,name,category_slug,brand_slug\n"
            "new-sofa,New Oak Sofa,sofas,kora\n"
            "existing-sofa,Dup Existing,sofas,kora\n"
            "bad-cat-sofa,Bad Cat,hidden-cat,kora\n"
            "dup-slug,Dup 1,sofas,kora\n"
            "dup-slug,Dup 2,sofas,kora\n"
        ).encode("utf-8")
        p_csv = parse_csv_bytes(csv_bytes)
        mapping = {"data": auto_map_headers("products", "data", p_csv.sheets[0].headers)}
        out_create = CatalogueImportValidationService.validate(
            import_type="products", import_mode="CREATE_ONLY",
            source_file_sha256="a" * 64, parsed=p_csv, mapping_config=mapping, refs=refs,
        )
        self.assertEqual(out_create.total_rows, 5)
        self.assertEqual(out_create.valid_rows, 1)
        self.assertEqual(out_create.invalid_rows, 4)

        out_update = CatalogueImportValidationService.validate(
            import_type="products", import_mode="UPDATE_ONLY",
            source_file_sha256="a" * 64, parsed=p_csv, mapping_config=mapping, refs=refs,
        )
        # Only `existing-sofa` resolves cleanly in UPDATE_ONLY.
        self.assertEqual(out_update.proposed_updates, 1)

        # Validate offer unapproved URL rejection.
        offer_csv = (
            "variant_sku,retailer_slug,external_product_identifier,product_url,currency,current_price,availability_status,price_observed_at\n"
            "EX-001,shop-in,EXT-1,https://evil.example.com/item,INR,9999.00,in_stock,2026-12-20T00:00:00Z\n"
            "EX-001,shop-in,EXT-2,https://shop.example.com/item,INR,9999.00,in_stock,\n"
        ).encode("utf-8")
        po = parse_csv_bytes(offer_csv)
        oo = CatalogueImportValidationService.validate(
            import_type="offers", import_mode="CREATE_ONLY",
            source_file_sha256="b" * 64, parsed=po,
            mapping_config={"data": auto_map_headers("offers", "data", po.sheets[0].headers)},
            refs=refs,
        )
        self.assertEqual(oo.invalid_rows, 2)
        self.assertIn("UNAPPROVED_RETAILER_URL", oo.rows[0].error_codes)
        self.assertIn("MISSING_PRICE_TIMESTAMP", oo.rows[1].error_codes)

    def test_executor_dependencies_draft_only_revoke_cancel_uncertain_and_retention(self) -> None:
        # Confirm worker registered safely without auto-retry in production.
        spec = TASK_REGISTRY["catalogue_import"]
        self.assertFalse(spec.allow_in_production)
        self.assertFalse(spec.auto_retry_allowed)

        actor = uuid4()
        job_id = uuid4()
        r_prod = ImportRowPreviewItem(
            id=uuid4(), sheet_name="Products", row_number=2,
            normalized_payload={"slug": "p-fail", "name": "Fail Prod", "category_slug": "sofas"},
            validation_status="valid", execution_status="pending",
        )
        r_var = ImportRowPreviewItem(
            id=uuid4(), sheet_name="Variants", row_number=2,
            normalized_payload={"product_slug": "p-fail", "sku": "SKU-F1", "variant_name": "Default"},
            validation_status="valid", execution_status="pending",
        )
        r_ok = ImportRowPreviewItem(
            id=uuid4(), sheet_name="Products", row_number=3,
            normalized_payload={"slug": "p-ok", "name": "Ok Prod", "category_slug": "sofas", "publication_status": "published"},
            validation_status="valid", execution_status="pending",
        )
        from app.services.import_validator import compute_validation_snapshot_hash
        snap = compute_validation_snapshot_hash(source_file_sha256="c" * 64, mapping_config={}, import_mode="CREATE_ONLY")
        row_types = {r_prod.id: "products", r_var.id: "variants", r_ok.id: "products"}

        # Stale snapshot rejected.
        with self.assertRaises(Exception):
            execute_validated_import_batches(
                job_id=job_id, actor_user_id=actor, import_mode="CREATE_ONLY",
                source_file_sha256="c" * 64, mapping_config={}, confirmed_snapshot_hash="0" * 64,
                allow_partial_import=False, rows=[r_ok], row_sheet_types=row_types, hooks=_FakeHooks(),
            )

        # Parent failure skips child variant; p-ok forced to draft even if input said published!
        hooks = _FakeHooks(fail_products={"p-fail"})
        res = execute_validated_import_batches(
            job_id=job_id, actor_user_id=actor, import_mode="CREATE_ONLY",
            source_file_sha256="c" * 64, mapping_config={}, confirmed_snapshot_hash=snap,
            allow_partial_import=True, rows=[r_var, r_prod, r_ok], row_sheet_types=row_types, hooks=hooks,
        )
        self.assertEqual(res["status"], "partially_completed")
        self.assertEqual(res["skipped_rows"], 1)  # dependent variant skipped
        self.assertEqual(hooks.applied[0][1]["publication_status"], "draft")

        # Permission revocation halts batch.
        hooks_revoked = _FakeHooks(allow_perms=False)
        res_rev = execute_validated_import_batches(
            job_id=job_id, actor_user_id=actor, import_mode="CREATE_ONLY",
            source_file_sha256="c" * 64, mapping_config={}, confirmed_snapshot_hash=snap,
            allow_partial_import=False, rows=[r_ok], row_sheet_types=row_types, hooks=hooks_revoked,
        )
        self.assertEqual(res_rev["status"], "failed")
        self.assertIn("catalogue.import.permission_revoked", hooks_revoked.audits)

        # Uncertain commit stops immediately with `reconciliation_required` (no blind retry).
        hooks_unc = _FakeHooks(uncertain_on_slug="p-ok")
        res_unc = execute_validated_import_batches(
            job_id=job_id, actor_user_id=actor, import_mode="CREATE_ONLY",
            source_file_sha256="c" * 64, mapping_config={}, confirmed_snapshot_hash=snap,
            allow_partial_import=False, rows=[r_ok], row_sheet_types=row_types, hooks=hooks_unc,
        )
        self.assertEqual(res_unc["status"], "reconciliation_required")

        # Cooperative cancellation.
        res_can = execute_validated_import_batches(
            job_id=job_id, actor_user_id=actor, import_mode="CREATE_ONLY",
            source_file_sha256="c" * 64, mapping_config={}, confirmed_snapshot_hash=snap,
            allow_partial_import=False, rows=[r_ok], row_sheet_types=row_types,
            hooks=_FakeHooks(), is_cancel_requested=lambda: True,
        )
        self.assertEqual(res_can["status"], "cancelled")

        # Retention guard protects active & reconciliation_required jobs.
        from app.schemas.imports import ImportJobResponse
        now = datetime.now(timezone.utc)
        base_job = ImportJobResponse(
            id=uuid4(), created_by=actor, import_type="products", import_mode="CREATE_ONLY",
            template_version=TEMPLATE_VERSION, source_filename="a.csv", source_file_sha256="a" * 64,
            source_mime_type="text/csv", source_size_bytes=10, status="reconciliation_required",
            validation_version="imp-val-v1.0.0", mapping_config={},
            retention_expires_at=now - timedelta(days=2), created_at=now - timedelta(days=10), updated_at=now,
        )
        self.assertFalse(is_import_eligible_for_retention_purge(base_job, now=now))
        self.assertTrue(is_import_eligible_for_retention_purge(base_job.model_copy(update={"status": "completed"}), now=now))

    def test_representative_scale_benchmarks_100_1000_10000_rows(self) -> None:
        refs = _refs()
        for count in (100, 1_000, 10_000):
            lines = ["slug,name,category_slug,brand_slug"] + [
                f"prod-{i},Synthetic Chair {i},sofas,kora" for i in range(count)
            ]
            raw = "\n".join(lines).encode("utf-8")
            t0 = time.perf_counter()
            parsed = parse_csv_bytes(raw, limits=ImportLimits(max_total_rows=10_000))
            out = CatalogueImportValidationService.validate(
                import_type="products", import_mode="CREATE_ONLY",
                source_file_sha256="d" * 64, parsed=parsed,
                mapping_config={"data": auto_map_headers("products", "data", parsed.sheets[0].headers)},
                refs=refs,
            )
            elapsed = time.perf_counter() - t0
            self.assertEqual(out.valid_rows, count)
            print(f"BENCHMARK rows={count} elapsed_s={elapsed:.4f} throughput_rps={count / max(elapsed, 1e-6):.1f}", flush=True)

    def test_unauthenticated_import_endpoints_rejected(self) -> None:
        app = FastAPI()
        register_exception_handlers(app, get_settings())
        app.include_router(api_v1_router, prefix="/api/v1")
        client = TestClient(app)
        self.assertEqual(client.get("/api/v1/admin/imports/templates").status_code, 401)
        self.assertEqual(client.post("/api/v1/admin/imports").status_code, 401)

    def test_xlsx_external_relationship_and_malformed_row_index_rejected(self) -> None:
        import io as _io
        import zipfile as _zf
        from app.services.import_parser import ImportFileSecurityError, parse_xlsx_bytes

        def _make_zip(rels_xml: str, sheet_xml: str) -> bytes:
            buf = _io.BytesIO()
            with _zf.ZipFile(buf, "w") as z:
                z.writestr(
                    "[Content_Types].xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
                )
                z.writestr(
                    "xl/workbook.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets><sheet name="data" sheetId="1" r:id="rId1"/></sheets></workbook>',
                )
                z.writestr("xl/_rels/workbook.xml.rels", rels_xml)
                z.writestr("xl/worksheets/sheet1.xml", sheet_xml)
            return buf.getvalue()

        ext_rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="https://evil.example/sheet.xml" TargetMode="External"/>'
            '</Relationships>'
        )
        ok_sheet = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>'
        )
        with self.assertRaises(ImportFileSecurityError):
            parse_xlsx_bytes(_make_zip(ext_rels, ok_sheet))

        ok_rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            '</Relationships>'
        )
        bad_row_sheet = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="not-an-int"/></sheetData></worksheet>'
        )
        with self.assertRaises(ImportFileSecurityError):
            parse_xlsx_bytes(_make_zip(ok_rels, bad_row_sheet))


if __name__ == "__main__":
    unittest.main()
