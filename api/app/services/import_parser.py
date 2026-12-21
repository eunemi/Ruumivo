"""Hardened stdlib CSV/XLSX parser & versioned template generator (PART 13.11).

Zero unapproved dependencies (`openpyxl` and `defusedxml` are NOT installed):
  - CSV uses Python's stdlib `csv` module (UTF-8 / BOM, quoted fields, strict bounds).
  - XLSX uses stdlib `zipfile` + entity-safe `xml.etree.ElementTree` with strict
    guards against ZIP bombs, XXE/DTD/ENTITY, macros/XLSM, external links, legacy XLS,
    executables, arbitrary archives, and `<f>` formula cells.
"""

from __future__ import annotations

import codecs
import csv
from dataclasses import dataclass
import io
import re
from xml.sax.saxutils import escape as xml_escape
import xml.etree.ElementTree as ET
import zipfile

from app.schemas.imports import (
    DEFAULT_IMPORT_LIMITS,
    TEMPLATE_VERSION,
    ImportLimits,
    ImportTemplateSummary,
    ImportType,
    TemplateFieldSpec,
    is_formula_injection_value,
    neutralize_csv_formula_cell,
)

_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_MAGIC = b"PK\x03\x04"
_ELF_MAGIC = b"\x7fELF"
_PE_MAGIC = b"MZ"
_DTD_ENTITY_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)", re.IGNORECASE)
_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")
_OOXML_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_MAX_ZIP_ENTRIES = 200


class ImportFileSecurityError(ValueError):
    """Raised when an uploaded file fails structural or security checks."""


@dataclass(frozen=True, slots=True)
class ParsedWorksheet:
    sheet_name: str
    headers: tuple[str, ...]
    rows: tuple[tuple[int, dict[str, str]], ...]  # (1-based Excel/CSV row number >= 2, {header: text})


@dataclass(frozen=True, slots=True)
class ParsedImportFile:
    file_format: str  # "csv" | "xlsx"
    sheets: tuple[ParsedWorksheet, ...]


# ---------------------------------------------------------------------------
# Versioned Official Template Definitions (Synthetically labeled examples)
# ---------------------------------------------------------------------------
TEMPLATE_SPECS: dict[ImportType, ImportTemplateSummary] = {
    "products": ImportTemplateSummary(
        template_type="products",
        title="Products Template",
        version=TEMPLATE_VERSION,
        description="Canonical furniture product records (always imported as draft).",
        supported_formats=["csv", "xlsx"],
        required_permissions=["admin.access", "catalogue.read", "catalogue.import.execute", "catalogue.products.create"],
        fields=[
            TemplateFieldSpec(name="slug", required=True, data_type="slug", description="Unique lowercase hyphenated product slug (2-120 chars).", relationship_key="product.slug", example="example-oak-sofa"),
            TemplateFieldSpec(name="name", required=True, data_type="text", description="Display product title (2-160 chars).", example="Example Oak Sofa"),
            TemplateFieldSpec(name="category_slug", required=True, data_type="slug", description="Existing active furniture category slug (never auto-created).", relationship_key="category.slug", example="sofas"),
            TemplateFieldSpec(name="brand_slug", required=False, data_type="slug", description="Existing active brand slug (leave blank if unknown).", relationship_key="brand.slug", example="example-brand"),
            TemplateFieldSpec(name="short_description", required=False, data_type="text", description="Concise summary (<= 300 chars).", example="Synthetic example product row."),
            TemplateFieldSpec(name="description", required=False, data_type="text", description="Full description (<= 5000 chars).", example="Replace with verified catalogue copy before importing."),
            TemplateFieldSpec(name="manufacturer_model_number", required=False, data_type="text", description="Preserved as text.", example="MOD-001"),
            TemplateFieldSpec(name="style_slugs", required=False, data_type="csv_list", description="Comma-separated active interior style slugs.", example="minimalist,japandi"),
            TemplateFieldSpec(name="room_types", required=False, data_type="csv_list", description="Comma-separated canonical room_type keys.", allowed_values=["living_room", "bedroom", "kitchen", "dining_room", "home_office", "bathroom", "balcony", "other"], example="living_room"),
        ],
        notes=["Newly imported products always start in draft status.", "Delete the synthetic example row before uploading."],
    ),
    "variants": ImportTemplateSummary(
        template_type="variants",
        title="Product Variants Template",
        version=TEMPLATE_VERSION,
        description="Concrete SKU variants linked to canonical product slugs.",
        supported_formats=["csv", "xlsx"],
        required_permissions=["admin.access", "catalogue.read", "catalogue.import.execute", "catalogue.variants.manage"],
        fields=[
            TemplateFieldSpec(name="product_slug", required=True, data_type="slug", description="Existing or same-file product slug.", relationship_key="product.slug", example="example-oak-sofa"),
            TemplateFieldSpec(name="sku", required=True, data_type="text", description="Unique SKU preserved strictly as text.", relationship_key="variant.sku", example="00123-OAK"),
            TemplateFieldSpec(name="variant_name", required=True, data_type="text", description="Display variant name.", example="Natural Oak"),
            TemplateFieldSpec(name="is_default", required=False, data_type="boolean", description="true or false.", allowed_values=["true", "false"], example="true"),
            TemplateFieldSpec(name="color_name", required=False, data_type="text", description="Color label.", example="Natural Oak"),
            TemplateFieldSpec(name="color_hex", required=False, data_type="hex", description="#RRGGBB color swatch.", example="#C8A988"),
            TemplateFieldSpec(name="width_mm", required=False, data_type="integer", description="Canonical width in millimeters (blank = unknown).", example="1800"),
            TemplateFieldSpec(name="depth_mm", required=False, data_type="integer", description="Canonical depth in millimeters.", example="850"),
            TemplateFieldSpec(name="height_mm", required=False, data_type="integer", description="Canonical height in millimeters.", example="800"),
            TemplateFieldSpec(name="weight_grams", required=False, data_type="integer", description="Weight in grams.", example="42000"),
        ],
        notes=["Unknown dimensions stay blank — never enter 0."],
    ),
    "attributes": ImportTemplateSummary(
        template_type="attributes",
        title="Product & Variant Attributes Template",
        version=TEMPLATE_VERSION,
        description="Typed dynamic attribute values validated against existing definitions.",
        supported_formats=["csv", "xlsx"],
        required_permissions=["admin.access", "catalogue.read", "catalogue.import.execute", "catalogue.attributes.manage"],
        fields=[
            TemplateFieldSpec(name="target_scope", required=True, data_type="enum", description="product or variant.", allowed_values=["product", "variant"], example="product"),
            TemplateFieldSpec(name="product_slug", required=True, data_type="slug", description="Parent product slug.", relationship_key="product.slug", example="example-oak-sofa"),
            TemplateFieldSpec(name="variant_sku", required=False, data_type="text", description="Required when target_scope=variant.", relationship_key="variant.sku", example=""),
            TemplateFieldSpec(name="attribute_code", required=True, data_type="text", description="Existing active attribute code.", relationship_key="attribute.code", example="frame_material"),
            TemplateFieldSpec(name="value", required=True, data_type="text", description="Typed value (multi_enum comma-separated).", example="solid_oak"),
        ],
        notes=["Unknown attribute definitions are rejected (never auto-created)."],
    ),
    "offers": ImportTemplateSummary(
        template_type="offers",
        title="Retailer Offers Template",
        version=TEMPLATE_VERSION,
        description="External merchant listings linked to SKUs and active retailers.",
        supported_formats=["csv", "xlsx"],
        required_permissions=["admin.access", "catalogue.read", "catalogue.import.execute", "catalogue.offers.manage"],
        fields=[
            TemplateFieldSpec(name="variant_sku", required=True, data_type="text", description="Existing or same-file variant SKU.", relationship_key="variant.sku", example="00123-OAK"),
            TemplateFieldSpec(name="retailer_slug", required=True, data_type="slug", description="Existing active retailer slug.", relationship_key="retailer.slug", example="example-retailer"),
            TemplateFieldSpec(name="external_product_identifier", required=True, data_type="text", description="Merchant identifier preserved as text.", relationship_key="offer.external_id", example="EXT-0001"),
            TemplateFieldSpec(name="product_url", required=True, data_type="https_url", description="HTTPS URL matching retailer's verified active domain.", example="https://shop.example.com/item-001"),
            TemplateFieldSpec(name="currency", required=True, data_type="enum", description="ISO currency code.", allowed_values=["INR", "USD", "EUR", "GBP"], example="INR"),
            TemplateFieldSpec(name="current_price", required=False, data_type="decimal", description="Observed price (blank = unknown).", example="24999.00"),
            TemplateFieldSpec(name="reference_price", required=False, data_type="decimal", description="Reference price (optional).", example="29999.00"),
            TemplateFieldSpec(name="reference_price_type", required=False, data_type="enum", description="Verification type.", allowed_values=["unverified", "mrp_verified", "list_price_verified"], example="unverified"),
            TemplateFieldSpec(name="availability_status", required=True, data_type="enum", description="Observed availability.", allowed_values=["in_stock", "out_of_stock", "preorder", "unknown"], example="unknown"),
            TemplateFieldSpec(name="price_observed_at", required=False, data_type="iso_datetime", description="Required when current_price is set.", example="2026-12-20T00:00:00Z"),
            TemplateFieldSpec(name="availability_observed_at", required=False, data_type="iso_datetime", description="UTC ISO-8601 observation timestamp.", example="2026-12-20T00:00:00Z"),
            TemplateFieldSpec(name="source_reference", required=False, data_type="text", description="Internal observation source reference.", example="synthetic-example"),
        ],
        notes=["Ruumivo does not fetch remote URLs or scrape merchant sites."],
    ),
    "price_availability": ImportTemplateSummary(
        template_type="price_availability",
        title="Price & Availability Updates Template",
        version=TEMPLATE_VERSION,
        description="Targeted observation updates for existing retailer offers.",
        supported_formats=["csv", "xlsx"],
        required_permissions=["admin.access", "catalogue.read", "catalogue.import.execute", "catalogue.offers.manage"],
        fields=[
            TemplateFieldSpec(name="retailer_slug", required=True, data_type="slug", description="Existing active retailer slug.", relationship_key="retailer.slug", example="example-retailer"),
            TemplateFieldSpec(name="external_product_identifier", required=True, data_type="text", description="Existing merchant identifier (text).", relationship_key="offer.external_id", example="EXT-0001"),
            TemplateFieldSpec(name="currency", required=True, data_type="enum", description="ISO currency matching offer.", allowed_values=["INR", "USD", "EUR", "GBP"], example="INR"),
            TemplateFieldSpec(name="current_price", required=False, data_type="decimal", description="Observed price (blank leaves unchanged).", example="23999.00"),
            TemplateFieldSpec(name="availability_status", required=False, data_type="enum", description="Observed availability.", allowed_values=["in_stock", "out_of_stock", "preorder", "unknown"], example="in_stock"),
            TemplateFieldSpec(name="price_observed_at", required=False, data_type="iso_datetime", description="UTC timestamp for price observation.", example="2026-12-20T00:00:00Z"),
            TemplateFieldSpec(name="availability_observed_at", required=False, data_type="iso_datetime", description="UTC timestamp for availability observation.", example="2026-12-20T00:00:00Z"),
        ],
        notes=["Stale out-of-order observations are rejected during execution."],
    ),
    "workbook": ImportTemplateSummary(
        template_type="workbook",
        title="Combined Multi-Sheet Workbook",
        version=TEMPLATE_VERSION,
        description="Single XLSX workbook with Products, Variants, Attributes, Offers, and Instructions tabs.",
        supported_formats=["xlsx"],
        required_permissions=["admin.access", "catalogue.read", "catalogue.import.execute"],
        fields=[],
        notes=["Uses hardened stdlib OOXML generator/parser; openpyxl is not installed or approved yet."],
    ),
}

SHEET_TYPE_MAP: dict[str, ImportType] = {
    "products": "products",
    "variants": "variants",
    "attributes": "attributes",
    "offers": "offers",
    "price_availability": "price_availability",
}


def generate_csv_template(template_type: ImportType) -> bytes:
    """Generates a UTF-8 CSV template with header row and clearly labeled synthetic example."""
    spec = TEMPLATE_SPECS[template_type]
    if template_type == "workbook":
        raise ValueError("Combined workbook template is available in XLSX format only.")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([f.name for f in spec.fields])
    writer.writerow([neutralize_csv_formula_cell(f.example) for f in spec.fields])
    return buf.getvalue().encode("utf-8-sig")


def _col_letter(index_zero: int) -> str:
    n = index_zero + 1
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _sheet_xml(rows: list[list[str]]) -> bytes:
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<worksheet xmlns="{_OOXML_MAIN_NS}"><sheetData>',
    ]
    for r_idx, row in enumerate(rows, start=1):
        parts.append(f'<row r="{r_idx}">')
        for c_idx, val in enumerate(row):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            safe = xml_escape(neutralize_csv_formula_cell(val))
            parts.append(f'<c r="{ref}" t="inlineStr"><is><t>{safe}</t></is></c>')
        parts.append("</row>")
    parts.append("</sheetData></worksheet>")
    return "".join(parts).encode("utf-8")


def generate_xlsx_template(template_type: ImportType) -> bytes:
    """Builds a clean, macro-free, formula-free OOXML `.xlsx` template using stdlib zipfile."""
    if template_type == "workbook":
        sheet_defs = [
            ("Products", TEMPLATE_SPECS["products"]),
            ("Variants", TEMPLATE_SPECS["variants"]),
            ("Attributes", TEMPLATE_SPECS["attributes"]),
            ("Offers", TEMPLATE_SPECS["offers"]),
        ]
    else:
        sheet_defs = [(template_type.capitalize(), TEMPLATE_SPECS[template_type])]

    instr_rows: list[list[str]] = [
        ["Ruumivo Bulk Import Template", TEMPLATE_VERSION, "SYNTHETIC EXAMPLES ONLY — DELETE BEFORE PRODUCTION UPLOAD"],
        ["Sheet", "Field", "Required", "Type", "Allowed Values", "Description"],
    ]
    for s_name, spec in sheet_defs:
        for f in spec.fields:
            instr_rows.append([
                s_name, f.name, "yes" if f.required else "no", f.data_type,
                ", ".join(f.allowed_values) if f.allowed_values else "", f.description,
            ])

    all_sheets: list[tuple[str, list[list[str]]]] = [
        (s_name, [[f.name for f in spec.fields], [f.example for f in spec.fields]])
        for s_name, spec in sheet_defs
    ]
    all_sheets.append(("Instructions", instr_rows))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(all_sheets) + 1)
        )
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            f"{overrides}</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{_PKG_REL_NS}">'
            f'<Relationship Id="rId1" Type="{_REL_NS}/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        wb_sheets = "".join(
            f'<sheet name="{xml_escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
            for i, (name, _) in enumerate(all_sheets, start=1)
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<workbook xmlns="{_OOXML_MAIN_NS}" xmlns:r="{_REL_NS}"><sheets>{wb_sheets}</sheets></workbook>',
        )
        wb_rels = "".join(
            f'<Relationship Id="rId{i}" Type="{_REL_NS}/worksheet" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(all_sheets) + 1)
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="{_PKG_REL_NS}">{wb_rels}</Relationships>',
        )
        for i, (_, s_rows) in enumerate(all_sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(s_rows))

    return buf.getvalue()


# ---------------------------------------------------------------------------
# Hardened File Inspection & Parsing
# ---------------------------------------------------------------------------
def _safe_xml_from_bytes(raw: bytes, *, context: str) -> ET.Element:
    if _DTD_ENTITY_RE.search(raw):
        raise ImportFileSecurityError(f"XML DTD/ENTITY declarations are forbidden in {context}.")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ImportFileSecurityError(f"Malformed XML inside {context}.") from exc


def _col_ref_to_index(ref: str) -> int | None:
    m = _CELL_REF_RE.match(ref.upper())
    if not m:
        return None
    idx = 0
    for ch in m.group(1):
        idx = idx * 26 + (ord(ch) - 64)
    return idx - 1


def parse_csv_bytes(
    raw: bytes,
    *,
    sheet_name: str = "data",
    limits: ImportLimits = DEFAULT_IMPORT_LIMITS,
) -> ParsedImportFile:
    if not raw:
        raise ImportFileSecurityError("Uploaded CSV file is empty.")
    if len(raw) > limits.max_upload_bytes:
        raise ImportFileSecurityError(f"CSV file exceeds maximum allowed size ({limits.max_upload_bytes} bytes).")
    if raw.startswith((_OLE2_MAGIC, _ZIP_MAGIC, _ELF_MAGIC, _PE_MAGIC)):
        raise ImportFileSecurityError("Binary/archive file content is not valid CSV.")
    if b"\x00" in raw:
        raise ImportFileSecurityError("NUL bytes are not allowed in CSV uploads.")

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportFileSecurityError("CSV file must be valid UTF-8 encoded text.") from exc

    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        raw_header = next(reader)
    except StopIteration as exc:
        raise ImportFileSecurityError("CSV file has no header row.") from exc
    except csv.Error as exc:
        raise ImportFileSecurityError("Malformed CSV header.") from exc

    headers = tuple(h.strip() for h in raw_header)
    if not headers or all(not h for h in headers):
        raise ImportFileSecurityError("CSV header row must contain column names.")
    if len(headers) > limits.max_columns_per_sheet:
        raise ImportFileSecurityError(f"Worksheet exceeds max column limit ({limits.max_columns_per_sheet}).")
    if len(headers) != len(set(headers)):
        raise ImportFileSecurityError("Duplicate column headings found in CSV header.")

    rows: list[tuple[int, dict[str, str]]] = []
    try:
        for row_idx, raw_row in enumerate(reader, start=2):
            if len(raw_row) > limits.max_columns_per_sheet:
                raise ImportFileSecurityError(f"Row {row_idx} exceeds max column limit.")
            if all(not cell.strip() for cell in raw_row):
                continue
            if len(rows) >= limits.max_total_rows:
                raise ImportFileSecurityError(f"Import exceeds maximum row limit ({limits.max_total_rows}).")
            record: dict[str, str] = {}
            for col_idx, header in enumerate(headers):
                val = raw_row[col_idx].strip() if col_idx < len(raw_row) else ""
                if len(val) > limits.max_cell_chars:
                    raise ImportFileSecurityError(f"Cell value too long at row {row_idx}, column '{header}'.")
                if is_formula_injection_value(val):
                    raise ImportFileSecurityError(f"Formula-like cell value rejected at row {row_idx}, column '{header}'.")
                record[header] = val
            rows.append((row_idx, record))
    except csv.Error as exc:
        raise ImportFileSecurityError("Malformed CSV row detected.") from exc

    return ParsedImportFile(
        file_format="csv",
        sheets=(ParsedWorksheet(sheet_name=sheet_name, headers=headers, rows=tuple(rows)),),
    )


def parse_xlsx_bytes(
    raw: bytes,
    *,
    limits: ImportLimits = DEFAULT_IMPORT_LIMITS,
) -> ParsedImportFile:
    if not raw:
        raise ImportFileSecurityError("Uploaded XLSX file is empty.")
    if len(raw) > limits.max_upload_bytes:
        raise ImportFileSecurityError(f"XLSX file exceeds maximum allowed size ({limits.max_upload_bytes} bytes).")
    if raw.startswith(_OLE2_MAGIC):
        raise ImportFileSecurityError("Legacy binary .xls files are not supported.")
    if not raw.startswith(_ZIP_MAGIC):
        raise ImportFileSecurityError("Uploaded file is not a valid XLSX OOXML archive.")

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw), "r")
    except zipfile.BadZipFile as exc:
        raise ImportFileSecurityError("Corrupted or invalid XLSX archive.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > _MAX_ZIP_ENTRIES:
            raise ImportFileSecurityError("XLSX archive contains too many entries.")

        total_uncompressed = 0
        names_lower: set[str] = set()
        for info in infos:
            fname = info.filename
            fl = fname.lower()
            if ".." in fname or fname.startswith("/") or "\\" in fname:
                raise ImportFileSecurityError("Unsafe archive member path detected.")
            if fl.endswith("vbaproject.bin") or "xl/macrosheets/" in fl or "xl/externallinks/" in fl:
                raise ImportFileSecurityError("Macros and external workbook links are forbidden.")
            total_uncompressed += info.file_size
            if total_uncompressed > limits.max_zip_uncompressed_bytes:
                raise ImportFileSecurityError("XLSX uncompressed content exceeds safety limit (zip bomb protection).")
            if info.compress_size > 0 and info.file_size > 4096:
                if (info.file_size / info.compress_size) > limits.max_zip_ratio:
                    raise ImportFileSecurityError("Suspicious XLSX compression ratio detected.")
            names_lower.add(fl)

        if "[content_types].xml" not in names_lower or "xl/workbook.xml" not in names_lower:
            raise ImportFileSecurityError("Archive is not a valid XLSX spreadsheet.")

        ct_bytes = zf.read("[Content_Types].xml")
        if b"macroEnabled" in ct_bytes or b"vbaProject" in ct_bytes:
            raise ImportFileSecurityError("Macro-enabled XLSM workbooks are forbidden.")
        _safe_xml_from_bytes(ct_bytes, context="[Content_Types].xml")

        # Load shared strings if present.
        shared_strings: list[str] = []
        if "xl/sharedstrings.xml" in names_lower:
            ss_name = next(i.filename for i in infos if i.filename.lower() == "xl/sharedstrings.xml")
            ss_root = _safe_xml_from_bytes(zf.read(ss_name), context="sharedStrings.xml")
            for si in ss_root.findall(f"{{{_OOXML_MAIN_NS}}}si"):
                text = "".join(t.text or "" for t in si.iter(f"{{{_OOXML_MAIN_NS}}}t"))
                shared_strings.append(text)

        wb_root = _safe_xml_from_bytes(zf.read("xl/workbook.xml"), context="workbook.xml")
        if wb_root.find(f"{{{_OOXML_MAIN_NS}}}externalReferences") is not None:
            raise ImportFileSecurityError("External workbook references are forbidden.")

        # Resolve sheet relationship targets.
        rels_map: dict[str, str] = {}
        rels_path = "xl/_rels/workbook.xml.rels"
        if rels_path in names_lower:
            rels_root = _safe_xml_from_bytes(zf.read(rels_path), context="workbook.xml.rels")
            for rel in rels_root.findall(f"{{{_PKG_REL_NS}}}Relationship"):
                rid = rel.attrib.get("Id")
                target_mode = rel.attrib.get("TargetMode", "").strip().lower()
                if target_mode == "external":
                    raise ImportFileSecurityError("External workbook relationship targets are forbidden.")
                target = rel.attrib.get("Target", "").lstrip("/")
                if ".." in target or "\\" in target:
                    raise ImportFileSecurityError("Unsafe workbook relationship target path detected.")
                if rid and target:
                    if target.startswith("xl/"):
                        rels_map[rid] = target
                    else:
                        rels_map[rid] = f"xl/{target}"

        sheet_elems = wb_root.findall(f".//{{{_OOXML_MAIN_NS}}}sheet")
        if not sheet_elems:
            raise ImportFileSecurityError("XLSX workbook contains no worksheets.")
        if len(sheet_elems) > limits.max_worksheets:
            raise ImportFileSecurityError(f"Workbook exceeds max worksheet limit ({limits.max_worksheets}).")

        parsed_sheets: list[ParsedWorksheet] = []
        total_data_rows = 0

        for idx, se in enumerate(sheet_elems, start=1):
            s_name = se.attrib.get("name", f"Sheet{idx}").strip()
            if s_name.lower() == "instructions":
                continue
            rid = se.attrib.get(f"{{{_REL_NS}}}id")
            target = rels_map.get(rid or "", f"xl/worksheets/sheet{idx}.xml")
            if target.lower() not in names_lower:
                continue
            ws_root = _safe_xml_from_bytes(zf.read(target), context=f"worksheet:{s_name}")

            raw_rows: dict[int, dict[int, str]] = {}
            max_col = -1
            for row_el in ws_root.findall(f".//{{{_OOXML_MAIN_NS}}}row"):
                try:
                    r_num = int(row_el.attrib.get("r", "0"))
                except ValueError as exc:
                    raise ImportFileSecurityError(
                        f"Malformed row index in sheet '{s_name}'."
                    ) from exc
                if r_num <= 0:
                    continue
                for c_el in row_el.findall(f"{{{_OOXML_MAIN_NS}}}c"):
                    if c_el.find(f"{{{_OOXML_MAIN_NS}}}f") is not None:
                        raise ImportFileSecurityError(
                            f"Formula cell rejected in sheet '{s_name}' row {r_num}. Replace formulas with literal values."
                        )
                    c_ref = c_el.attrib.get("r", "")
                    c_idx = _col_ref_to_index(c_ref)
                    if c_idx is None:
                        continue
                    if c_idx >= limits.max_columns_per_sheet:
                        raise ImportFileSecurityError(f"Worksheet '{s_name}' exceeds max column limit.")
                    max_col = max(max_col, c_idx)
                    c_type = c_el.attrib.get("t", "")
                    val = ""
                    if c_type == "inlineStr":
                        val = "".join(t.text or "" for t in c_el.iter(f"{{{_OOXML_MAIN_NS}}}t"))
                    elif c_type == "s":
                        v_el = c_el.find(f"{{{_OOXML_MAIN_NS}}}v")
                        if v_el is not None and v_el.text is not None:
                            try:
                                s_idx = int(v_el.text)
                            except ValueError as exc:
                                raise ImportFileSecurityError(
                                    f"Malformed shared-string index in sheet '{s_name}' row {r_num}."
                                ) from exc
                            val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                    elif c_type == "b":
                        v_el = c_el.find(f"{{{_OOXML_MAIN_NS}}}v")
                        val = "true" if (v_el is not None and v_el.text == "1") else "false"
                    else:
                        v_el = c_el.find(f"{{{_OOXML_MAIN_NS}}}v")
                        val = v_el.text if v_el is not None and v_el.text is not None else ""
                    val = val.strip()
                    if len(val) > limits.max_cell_chars:
                        raise ImportFileSecurityError(f"Oversized cell in sheet '{s_name}' row {r_num}.")
                    if is_formula_injection_value(val):
                        raise ImportFileSecurityError(f"Formula-like text rejected in sheet '{s_name}' row {r_num}.")
                    raw_rows.setdefault(r_num, {})[c_idx] = val

            if 1 not in raw_rows:
                continue
            header_map = raw_rows[1]
            headers = tuple(header_map.get(c, "").strip() for c in range(max_col + 1))
            if not headers or all(not h for h in headers):
                continue
            if len(headers) != len(set(headers)):
                raise ImportFileSecurityError(f"Duplicate column headings in sheet '{s_name}'.")

            sheet_rows: list[tuple[int, dict[str, str]]] = []
            for r_num in sorted(k for k in raw_rows.keys() if k >= 2):
                cells = raw_rows[r_num]
                rec = {headers[c]: cells.get(c, "") for c in range(len(headers)) if headers[c]}
                if all(not v for v in rec.values()):
                    continue
                total_data_rows += 1
                if total_data_rows > limits.max_total_rows:
                    raise ImportFileSecurityError(f"Import exceeds maximum row limit ({limits.max_total_rows}).")
                sheet_rows.append((r_num, rec))
            parsed_sheets.append(
                ParsedWorksheet(sheet_name=s_name, headers=headers, rows=tuple(sheet_rows))
            )

        if not parsed_sheets:
            raise ImportFileSecurityError("No data worksheets found in XLSX workbook.")
        return ParsedImportFile(file_format="xlsx", sheets=tuple(parsed_sheets))


def parse_import_upload(
    filename: str,
    raw_bytes: bytes,
    *,
    limits: ImportLimits = DEFAULT_IMPORT_LIMITS,
) -> ParsedImportFile:
    lower = filename.strip().lower()
    if ".." in filename or "/" in filename or "\\" in filename:
        raise ImportFileSecurityError("Unsafe filename detected.")
    if lower.endswith(".csv"):
        return parse_csv_bytes(raw_bytes, sheet_name="data", limits=limits)
    if lower.endswith(".xlsx"):
        return parse_xlsx_bytes(raw_bytes, limits=limits)
    raise ImportFileSecurityError(
        "Unsupported file format. Only .csv and macro-free .xlsx files are permitted."
    )
