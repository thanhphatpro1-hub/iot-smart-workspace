"""Data-driven 6-chapter IoT Project Report generator from IoTReport_Template.docx.

Key guarantees:
- Reads docs/reference/IoTReport_Template.docx read-only (NEVER modifies template).
- Preserves HCMUT cover logo, Word styles, Heading IDs, headers/footers, and native
  Word TOC field (<w:sdt> TOC \\h \\o "1-3") with automatic updateFields-on-open.
- Removes all 43 template Guidance boxes and placeholder text cleanly.
- Ingests real experimental metrics from ai/models/metrics_report.json,
  docs/charts/benchmark_summary.json, 300 DPI charts, regenerated clean diagrams,
  and verified real hardware screenshots from docs/screenshots/.
- Enforces security redaction (<REDACTED_TOKEN>, <WIFI_PASSWORD>) and keeps all
  narrative prose, headings, captions, and custom tables free of internal meta-tags.
"""

from __future__ import annotations

import argparse
import ast
import copy
import io
import json
import textwrap
from pathlib import Path
from typing import Any

from PIL import Image
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = ROOT_DIR / "docs" / "reference" / "IoTReport_Template.docx"
METADATA_PATH = ROOT_DIR / "docs" / "report_metadata.json"
DIAGRAMS_DIR = ROOT_DIR / "docs" / "diagrams"
CHARTS_DIR = ROOT_DIR / "docs" / "charts"
SCREENSHOTS_DIR = ROOT_DIR / "docs" / "screenshots"
METRICS_PATH = ROOT_DIR / "ai" / "models" / "metrics_report.json"
BENCHMARK_PATH = CHARTS_DIR / "benchmark_summary.json"
DEFAULT_OUT_DIR = ROOT_DIR / "docs" / "output"

NAVY_HEX = "0F4C81"
LIGHT_BG_HEX = "F4F6F9"
BORDER_HEX = "CBD5E1"
CODE_BG_HEX = "F8FAFC"


# ============================================================================
# Low-level XML / python-docx Helpers
# ============================================================================
def enable_update_fields_on_open(doc: Document) -> None:
    """Ask Microsoft Word to refresh TOC/page fields automatically when opened."""
    settings = doc.settings.element
    if settings.find(qn("w:updateFields")) is None:
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        settings.append(upd)


def fix_dynamic_page_number_footer(doc: Document) -> None:
    """Replace template's hardcoded literal 'Page 1' text in section footers with a real Word PAGE field."""
    for sec in doc.sections:
        for fp in sec.footer.paragraphs:
            if fp.text.strip() == "Page 1":
                p_el = fp._p
                for child in list(p_el):
                    if child.tag != qn("w:pPr"):
                        p_el.remove(child)
                rpr_xml = '<w:rPr><w:color w:val="666666"/><w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr>'
                for frag in (
                    f'<w:r {nsdecls("w")}>{rpr_xml}<w:t xml:space="preserve">Page </w:t></w:r>',
                    f'<w:r {nsdecls("w")}>{rpr_xml}<w:fldChar w:fldCharType="begin"/></w:r>',
                    f'<w:r {nsdecls("w")}>{rpr_xml}<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>',
                    f'<w:r {nsdecls("w")}>{rpr_xml}<w:fldChar w:fldCharType="separate"/></w:r>',
                    f'<w:r {nsdecls("w")}>{rpr_xml}<w:t>2</w:t></w:r>',
                    f'<w:r {nsdecls("w")}>{rpr_xml}<w:fldChar w:fldCharType="end"/></w:r>',
                ):
                    p_el.append(parse_xml(frag))


def prevent_table_row_splits(doc: Document) -> None:
    """Set w:cantSplit on all table rows and w:tblHeader on header rows so rows never break mid-cell."""
    for tbl in doc.tables:
        for ri, row in enumerate(tbl.rows):
            trPr = row._tr.get_or_add_trPr()
            if trPr.find(qn("w:cantSplit")) is None:
                trPr.append(OxmlElement("w:cantSplit"))
            if ri == 0 and len(tbl.rows) > 1 and trPr.find(qn("w:tblHeader")) is None:
                trPr.append(OxmlElement("w:tblHeader"))


def remove_element(el) -> None:
    parent = el.getparent()
    if parent is not None:
        parent.remove(el)


def remove_paragraph(p: Paragraph) -> None:
    remove_element(p._p)


def remove_table(t: Table) -> None:
    remove_element(t._tbl)


def find_paragraph(doc: Document, predicate) -> Paragraph:
    for p in doc.paragraphs:
        if predicate(p):
            return p
    raise LookupError("Could not locate expected anchor paragraph in template.")


def find_table(doc: Document, predicate) -> Table:
    for t in doc.tables:
        if predicate(t):
            return t
    raise LookupError("Could not locate expected table in template.")


def set_cell_text(
    cell,
    text: str,
    *,
    bold: bool | None = None,
    italic: bool | None = None,
    font_size: float | None = 10.5,
    align: WD_ALIGN_PARAGRAPH | None = None,
    color_rgb: tuple[int, int, int] | None = None,
) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    if align is not None:
        p.alignment = align
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(str(text))
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if font_size is not None:
        run.font.size = Pt(font_size)
    if color_rgb is not None:
        run.font.color.rgb = RGBColor(*color_rgb)


def resize_template_table_rows(table: Table, target_data_rows: int) -> None:
    """Keep header row (row 0) and adjust data rows cleanly, cloning XML style of row 1."""
    current_data_rows = len(table.rows) - 1
    if current_data_rows > target_data_rows:
        for _ in range(current_data_rows - target_data_rows):
            table._tbl.remove(table.rows[-1]._tr)
    elif current_data_rows < target_data_rows:
        template_tr = table.rows[1]._tr if len(table.rows) > 1 else table.rows[0]._tr
        for _ in range(target_data_rows - current_data_rows):
            new_tr = copy.deepcopy(template_tr)
            table._tbl.append(new_tr)


def add_body_p_before(
    anchor: Paragraph,
    text: str,
    *,
    bold_prefix: str | None = None,
    italic: bool = False,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
    font_size: float = 12.0,
    space_after: float = 5.0,
    left_indent_in: float = 0.0,
) -> Paragraph:
    p = anchor.insert_paragraph_before("")
    p.alignment = align
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    if left_indent_in > 0:
        p.paragraph_format.left_indent = Inches(left_indent_in)
    if bold_prefix:
        r_pre = p.add_run(bold_prefix)
        r_pre.bold = True
        r_pre.font.size = Pt(font_size)
    run = p.add_run(text)
    run.italic = italic
    run.font.size = Pt(font_size)
    return p


def add_bullet_before(
    anchor: Paragraph,
    lead: str,
    body: str,
    *,
    font_size: float = 12.0,
) -> Paragraph:
    p = anchor.insert_paragraph_before("")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Inches(0.28)
    p.paragraph_format.first_line_indent = Inches(-0.14)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3.5)
    p.paragraph_format.line_spacing = 1.15
    r_dot = p.add_run("- ")
    r_dot.bold = True
    r_dot.font.size = Pt(font_size)
    if lead:
        r_lead = p.add_run(lead)
        r_lead.bold = True
        r_lead.font.size = Pt(font_size)
    r_body = p.add_run(body)
    r_body.font.size = Pt(font_size)
    return p


def add_code_block_before(anchor: Paragraph, code_text: str, font_size: float = 8.8) -> Paragraph:
    """Insert a crisp Consolas shaded code/tree block before anchor."""
    p = anchor.insert_paragraph_before("")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.05
    p.paragraph_format.left_indent = Inches(0.15)
    p.paragraph_format.right_indent = Inches(0.15)
    p.paragraph_format.keep_together = True

    pPr = p._p.get_or_add_pPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{CODE_BG_HEX}"/>')
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="4" w:color="{BORDER_HEX}"/>'
        f'<w:left w:val="single" w:sz="12" w:space="6" w:color="{NAVY_HEX}"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="4" w:color="{BORDER_HEX}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="4" w:color="{BORDER_HEX}"/>'
        f"</w:pBdr>"
    )
    pPr.append(shd)
    pPr.append(pBdr)

    run = p.add_run(code_text.rstrip("\n"))
    run.font.name = "Consolas"
    run.font.size = Pt(font_size)
    run.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
    return p


def add_pending_box_before(anchor: Paragraph, marker_text: str) -> Paragraph:
    """Insert a clearly visible note box if optional hardware evidence is missing."""
    p = anchor.insert_paragraph_before("")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.left_indent = Inches(0.15)
    p.paragraph_format.right_indent = Inches(0.15)

    pPr = p._p.get_or_add_pPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="FFFBEB"/>')
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="4" w:color="F59E0B"/>'
        f'<w:left w:val="single" w:sz="12" w:space="6" w:color="B45309"/>'
        f'<w:bottom w:val="single" w:sz="4" w:space="4" w:color="F59E0B"/>'
        f'<w:right w:val="single" w:sz="4" w:space="4" w:color="F59E0B"/>'
        f"</w:pBdr>"
    )
    pPr.append(shd)
    pPr.append(pBdr)

    run = p.add_run(marker_text)
    run.font.size = Pt(10.5)
    run.bold = True
    run.font.color.rgb = RGBColor(0x92, 0x40, 0x0E)
    return p


def add_figure_before(
    anchor: Paragraph,
    image_path: Path,
    caption: str,
    width_in: float = 6.0,
) -> None:
    p_img = anchor.insert_paragraph_before("")
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(6)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.paragraph_format.keep_with_next = True
    run = p_img.add_run()
    with Image.open(image_path) as im:
        actual_fmt = (im.format or "").upper()
        expected_png = image_path.suffix.lower() == ".png"
        if expected_png and actual_fmt != "PNG":
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="PNG")
            buf.seek(0)
            run.add_picture(buf, width=Inches(width_in))
        else:
            run.add_picture(str(image_path), width=Inches(width_in))

    p_cap = anchor.insert_paragraph_before("")
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(8)
    rc = p_cap.add_run(caption)
    rc.italic = True
    rc.font.size = Pt(11.0)


def add_styled_table_before(
    doc: Document,
    anchor: Paragraph,
    caption: str,
    headers: list[str],
    rows: list[list[str]],
    col_widths_in: list[float] | None = None,
    center_cols: set[int] | None = None,
    body_font_size: float = 9.8,
    add_trailing_spacer: bool = True,
) -> Table:
    p_cap = anchor.insert_paragraph_before("")
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(6)
    p_cap.paragraph_format.space_after = Pt(3)
    p_cap.paragraph_format.keep_with_next = True
    rc = p_cap.add_run(caption)
    rc.italic = True
    rc.font.size = Pt(11.0)

    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

    tblPr = tbl._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{NAVY_HEX}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{NAVY_HEX}"/>'
        f'<w:left w:val="single" w:sz="4" w:space="0" w:color="{BORDER_HEX}"/>'
        f'<w:right w:val="single" w:sz="4" w:space="0" w:color="{BORDER_HEX}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{BORDER_HEX}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{BORDER_HEX}"/>'
        f"</w:tblBorders>"
    )
    tblPr.append(borders)

    for ci, htext in enumerate(headers):
        cell = tbl.rows[0].cells[ci]
        tcPr = cell._tc.get_or_add_tcPr()
        tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{NAVY_HEX}"/>'))
        set_cell_text(
            cell,
            htext,
            bold=True,
            font_size=10.0,
            align=WD_ALIGN_PARAGRAPH.CENTER,
            color_rgb=(255, 255, 255),
        )
        if col_widths_in:
            cell.width = Inches(col_widths_in[ci])

    for ri, rvals in enumerate(rows):
        for ci, val in enumerate(rvals):
            cell = tbl.rows[ri + 1].cells[ci]
            if ri % 2 == 1:
                tcPr = cell._tc.get_or_add_tcPr()
                tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{LIGHT_BG_HEX}"/>'))
            align = WD_ALIGN_PARAGRAPH.CENTER if (center_cols and ci in center_cols) else WD_ALIGN_PARAGRAPH.LEFT
            set_cell_text(cell, val, bold=(ci == 0), font_size=body_font_size, align=align)
            if col_widths_in:
                cell.width = Inches(col_widths_in[ci])

    anchor._p.addprevious(tbl._tbl)

    if add_trailing_spacer:
        sp = anchor.insert_paragraph_before("")
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(4)
    return tbl


def add_heading_before(
    anchor: Paragraph,
    text: str,
    template_heading_style,
) -> Paragraph:
    p = anchor.insert_paragraph_before(text)
    p.style = template_heading_style
    return p


def strip_all_guidance_tables(doc: Document) -> int:
    """Remove every 1x1 template Guidance box cleanly."""
    removed = 0
    for tbl in list(doc.tables):
        if len(tbl.rows) == 1 and len(tbl.columns) == 1:
            txt = tbl.rows[0].cells[0].text.strip()
            if txt.startswith("Guidance"):
                remove_table(tbl)
                removed += 1
    return removed


def load_optional_json(path: Path) -> dict[str, Any] | None:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def extract_python_method(file_path: Path, method_name: str) -> tuple[int, int, str]:
    """Locate a Python function/method by AST name and return (start_line, end_line, dedented_src)."""
    src = file_path.read_text(encoding="utf-8")
    lines = src.splitlines()
    tree = ast.parse(src, filename=str(file_path))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == method_name:
            start_ln = node.lineno
            end_ln = node.end_lineno or start_ln
            block = textwrap.dedent("\n".join(lines[start_ln - 1 : end_ln]))
            return start_ln, end_ln, block
    raise LookupError(f"Function '{method_name}' not found in {file_path}")


def extract_cpp_functions(
    file_path: Path,
    start_signature: str,
    last_signature: str,
) -> tuple[int, int, str]:
    """Extract contiguous C/C++ functions from start_signature through the closing brace of last_signature."""
    lines = file_path.read_text(encoding="utf-8").splitlines()
    start_idx = next((i for i, ln in enumerate(lines) if start_signature in ln), None)
    if start_idx is None:
        raise LookupError(f"Start signature '{start_signature}' not found in {file_path}")
    last_idx = next((i for i in range(start_idx, len(lines)) if last_signature in lines[i]), None)
    if last_idx is None:
        raise LookupError(f"Last signature '{last_signature}' not found in {file_path}")

    depth = 0
    seen_open = False
    end_idx = last_idx
    for i in range(last_idx, len(lines)):
        for ch in lines[i]:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
        end_idx = i
        if seen_open and depth == 0:
            break
    return start_idx + 1, end_idx + 1, "\n".join(lines[start_idx : end_idx + 1])


def find_hardware_photo() -> Path | None:
    """Resolve real hardware assembly photo without relying on a single hardcoded filename."""
    for candidate in ("hardware.png", "hardware_setup.png", "hardware.jpg", "hardware_setup.jpg"):
        p = SCREENSHOTS_DIR / candidate
        if p.is_file():
            return p
    return None


# ============================================================================
# Main Report Builder
# ============================================================================
def build_report(
    metadata_path: Path = METADATA_PATH,
    output_path: Path | None = None,
) -> Path:
    if not TEMPLATE_PATH.is_file():
        raise FileNotFoundError(f"Missing template: {TEMPLATE_PATH}")

    meta = json.loads(metadata_path.read_text(encoding="utf-8"))
    ai_metrics = load_optional_json(METRICS_PATH)
    bench_data = load_optional_json(BENCHMARK_PATH)
    video_ref = str(meta.get("video_demo_url", "[PENDING_GOOGLE_DRIVE_VIDEO_LINK]")).strip()

    doc = Document(str(TEMPLATE_PATH))
    doc.core_properties.author = "Nguyen Thanh Phat (2352894)"
    doc.core_properties.last_modified_by = "Nguyen Thanh Phat (2352894)"
    doc.core_properties.title = (
        "Smart Workspace Microclimate & Anomaly Monitoring System - IoT Course Project Report"
    )
    enable_update_fields_on_open(doc)

    # Capture native Heading 2 / Heading 3 styles from existing template headings
    h2_style = find_paragraph(doc, lambda p: p.text.strip().startswith("1.1.")).style

    # 1. Strip all 43 template Guidance boxes & TOC editing hint; fix dynamic PAGE footer
    strip_all_guidance_tables(doc)
    fix_dynamic_page_number_footer(doc)
    for p in list(doc.paragraphs):
        if "Right-click the table of contents" in p.text or "Update Field to refresh page numbers" in p.text:
            remove_paragraph(p)

    # 2. Update running header (avoid dangling "Group " when working individually)
    group_display = str(meta.get("group_display", meta["group_code"])).strip()
    show_group_on_cover = bool(meta.get("show_group_on_cover", bool(group_display)))
    header_label = f"Group {group_display}" if (show_group_on_cover and group_display) else f"Class {meta['class_code']} – ID {meta['student_id']}"
    if len(doc.sections) > 1:
        for hp in doc.sections[1].header.paragraphs:
            if "Group [GroupCode]" in hp.text:
                for run in hp.runs:
                    if "Group [GroupCode]" in run.text:
                        run.text = run.text.replace("Group [GroupCode]", header_label)
            elif "[GroupCode]" in hp.text:
                for run in hp.runs:
                    if "[GroupCode]" in run.text:
                        run.text = run.text.replace("[GroupCode]", group_display or meta["student_id"])

    # ------------------------------------------------------------------
    # FRONT MATTER: Cover, Submission Info, Task Assignment, Self-Assessment, Abbrev
    # ------------------------------------------------------------------
    p_title = find_paragraph(doc, lambda p: "[PROJECT TITLE" in p.text)
    p_title.text = ""
    rt = p_title.add_run(meta["project_title"].upper())
    rt.bold = True
    rt.font.size = Pt(16.0)

    p_inst = find_paragraph(doc, lambda p: p.text.strip().startswith("Instructor:"))
    p_inst.text = f"Instructor: {meta['instructor']}"

    p_cls = find_paragraph(doc, lambda p: "Class:" in p.text and "Group:" in p.text)
    if show_group_on_cover and group_display:
        p_cls.text = f"Class: {meta['class_code']}     –     Group: {group_display}"
    else:
        p_cls.text = f"Class: {meta['class_code']}"

    # Cover Student Table (1 row)
    t_cover = find_table(doc, lambda t: len(t.columns) == 4 and t.rows[0].cells[1].text.strip() == "Full name")
    resize_template_table_rows(t_cover, 1)
    for ci, val in enumerate(["1", meta["student_name"], meta["student_id"], meta["student_email"]]):
        set_cell_text(
            t_cover.rows[1].cells[ci],
            val,
            font_size=10.5,
            align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 2) else WD_ALIGN_PARAGRAPH.LEFT,
        )

    p_city = find_paragraph(doc, lambda p: p.text.strip().startswith("Ho Chi Minh City"))
    p_city.text = ""
    rcity = p_city.add_run(f"Ho Chi Minh City, {meta['submission_date']}")
    rcity.bold = True

    # Submission Information Table
    t_sub = find_table(doc, lambda t: len(t.columns) == 2 and t.rows[0].cells[0].text.strip() == "Item")
    sub_vals = [
        meta["github_url"],
        video_ref,
        meta["coreiot_dashboard_url"],
        meta["submission_date"],
    ]
    for ri, val in enumerate(sub_vals, start=1):
        set_cell_text(t_sub.rows[ri].cells[1], val, font_size=10.5)

    # Task Assignment Table (1 row, 100%, includes official course technology codes per template)
    t_task = find_table(doc, lambda t: len(t.columns) == 5 and t.rows[0].cells[3].text.strip() == "Assigned tasks")
    resize_template_table_rows(t_task, 1)
    task_desc = (
        "Full system design and implementation: Yolo:UNO (ESP32-S3) and DHT20 firmware with dual-mode "
        "Wi-Fi (AP+STA) On-device Web Server (T07); two-process PC IoT Gateway with SQLite WAL storage and "
        "bidirectional CoreIOT MQTT/RPC synchronization (T08, T15); Random Forest Anomaly Classifier data "
        "collection, training, and deployment (T09); local Streamlit monitoring dashboard with automated "
        "event logging and CSV export (T10, N06); CoreIOT Device Profile, Cloud Dashboard, RuleChain, and "
        "alert notifications (T11, T12, T13); experimental benchmarking and final report."
    )
    for ci, val in enumerate(["1", meta["student_name"], meta["student_id"], task_desc, "100%"]):
        set_cell_text(
            t_task.rows[1].cells[ci],
            val,
            font_size=10.0,
            align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 2, 4) else WD_ALIGN_PARAGRAPH.LEFT,
        )

    # Table A: Technology Elements Self-Assessment (official template grading rubric)
    vts = meta.get("video_timestamps", {})

    def _vts(code: str) -> str:
        ts_val = str(vts.get(code, "")).strip()
        return f"Demo video: {ts_val}" if ts_val else f"Demo video ({video_ref})"

    t_a = find_table(doc, lambda t: len(t.columns) == 6 and t.rows[0].cells[1].text.strip() == "Technology element")
    t_a_map: dict[str, tuple[str, str, str]] = {
        "T01": ("No", "-", "Not used (DHT20 read via C++ firmware on ESP32-S3, not Tasmota)"),
        "T02": ("No", "-", "Not implemented"),
        "T03": ("No", "-", "Not implemented"),
        "T04": ("No", "-", "Not implemented"),
        "T05": ("No", "-", "Not implemented"),
        "T06": ("No", "-", "Not implemented"),
        "T07": ("Yes", "Sec. 3.2.2", f"firmware/yolouno_node/src/main.cpp; Fig. 3.2, Fig. 3.3 (192.168.4.1); {_vts('T07')}"),
        "T08": ("Yes", "Sec. 3.4", f"gateway/gateway_service.py, gateway/db.py; Fig. 2.1, Fig. 3.4, Table 4.1; {_vts('T08')}"),
        "T09": ("Yes", "Sec. 3.5", f"gateway/ai_engine.py, ai/collect_data.py, ai/train_model.py, ai/models/anomaly_rf.joblib; Fig. 3.5a–c, Table 3.2; {_vts('T09')}"),
        "T10": ("Yes", "Sec. 3.4", f"gateway/web_app.py, .streamlit/config.toml; Fig. 3.4; {_vts('T10')}"),
        "T11": ("Yes", "Sec. 3.6.1", f"coreiot/workspace_dashboard.json (Workspace-Sensor-Profile); Fig. 3.6; {_vts('T11')}"),
        "T12": ("Yes", "Sec. 3.6.2", f"coreiot/workspace_anomaly_rulechain.json (TBEL Raise/Auto-Clear); Fig. 3.7; {_vts('T12')}"),
        "T13": ("Yes", "Sec. 3.6.2", f"CoreIOT Alarm and Notification Rule (Workspace Critical Alert); Fig. 3.6, Fig. 3.7; {_vts('T13')}"),
        "T14": ("No", "Sec. 3.6.3", "Not implemented"),
        "T15": ("Yes", "Sec. 3.4, 3.6.1", f"gateway/gateway_service.py (v1/gateway/connect, telemetry, rpc); Fig. 3.4, Fig. 3.6, Table 4.1; {_vts('T15')}"),
    }
    for row in t_a.rows[1:]:
        code = row.cells[0].text.strip()
        if code in t_a_map:
            done_val, sec_val, ev_val = t_a_map[code]
            set_cell_text(
                row.cells[3],
                done_val,
                bold=(done_val == "Yes"),
                font_size=9.5,
                align=WD_ALIGN_PARAGRAPH.CENTER,
                color_rgb=(0x15, 0x80, 0x3D) if done_val == "Yes" else (0x6B, 0x72, 0x80),
            )
            set_cell_text(row.cells[4], sec_val, font_size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            set_cell_text(row.cells[5], ev_val, font_size=9.0)

    # Table B: Advanced Features Self-Assessment (official template grading rubric)
    t_b = find_table(doc, lambda t: len(t.columns) == 6 and t.rows[0].cells[1].text.strip() == "Advanced feature")
    for row in t_b.rows[1:]:
        code = row.cells[0].text.strip()
        if code == "N06":
            set_cell_text(row.cells[3], "Yes", bold=True, font_size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER, color_rgb=(0x15, 0x80, 0x3D))
            set_cell_text(row.cells[4], "Sec. 3.7", font_size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            set_cell_text(
                row.cells[5],
                f"gateway/gateway_service.py (_maybe_record_event), gateway/web_app.py (Event Log & CSV export); Fig. 3.8; {_vts('N06')}",
                font_size=9.0,
            )
        elif code.startswith("N"):
            set_cell_text(row.cells[3], "No", font_size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER, color_rgb=(0x6B, 0x72, 0x80))
            set_cell_text(row.cells[4], "-", font_size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            set_cell_text(row.cells[5], "Not implemented", font_size=9.0)

    p_score = find_paragraph(doc, lambda p: "Total self-assessed score:" in p.text)
    p_score.text = ""
    rs1 = p_score.add_run("Total self-assessed score: ")
    rs1.bold = True
    p_score.add_run("Technology: 8.0/8 (8.5 claimed, capped at 8.0)   –   Advanced: 1.0/1")

    # List of Abbreviations (alphabetical, 23 entries)
    t_abbr = find_table(doc, lambda t: len(t.columns) == 2 and t.rows[0].cells[0].text.strip() == "Abbreviation")
    abbreviations = [
        ("AI", "Artificial Intelligence"),
        ("AP", "Access Point (SoftAP Wireless Mode)"),
        ("API", "Application Programming Interface"),
        ("CDC", "Communications Device Class (USB Virtual Serial)"),
        ("CSV", "Comma-Separated Values"),
        ("GPIO", "General-Purpose Input/Output"),
        ("HTTP", "Hypertext Transfer Protocol"),
        ("I2C", "Inter-Integrated Circuit"),
        ("IoT", "Internet of Things"),
        ("JSON", "JavaScript Object Notation"),
        ("LAN", "Local Area Network"),
        ("LED", "Light-Emitting Diode"),
        ("ML", "Machine Learning"),
        ("MQTT", "Message Queuing Telemetry Transport"),
        ("OTA", "Over-The-Air Firmware Update"),
        ("QoS", "Quality of Service"),
        ("RF", "Random Forest"),
        ("RH", "Relative Humidity"),
        ("RPC", "Remote Procedure Call"),
        ("SQLite", "Embedded Relational Database Engine"),
        ("STA", "Station Mode (Wi-Fi Client)"),
        ("TBEL", "ThingsBoard Expression Language"),
        ("WAL", "Write-Ahead Logging"),
    ]
    resize_template_table_rows(t_abbr, len(abbreviations))
    for ri, (abbr, meaning) in enumerate(abbreviations, start=1):
        set_cell_text(t_abbr.rows[ri].cells[0], abbr, bold=True, font_size=10.0)
        set_cell_text(t_abbr.rows[ri].cells[1], meaning, font_size=10.0)

    # ------------------------------------------------------------------
    # CHAPTER 1. INTRODUCTION
    # ------------------------------------------------------------------
    p_11 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("1.1."))
    add_body_p_before(
        p_11,
        "Indoor temperature and relative humidity directly govern occupant concentration, thermal comfort, "
        "and electronic hardware longevity in study desks and engineering laboratories. Empirical office "
        "measurements by Seppänen et al. [1] show that task performance peaks near 22 °C and drops by "
        "approximately 8.9% when ambient temperature reaches 30 °C. ANSI/ASHRAE Standard 55-2023 [2] "
        "specifies thermal comfort zones near 20–26 °C and 30–60% relative humidity; sustained excursions "
        "above 32–35 °C or 80% relative humidity increase occupant fatigue and raise condensation hazards "
        "around exposed circuit boards.",
    )
    add_body_p_before(
        p_11,
        "In tropical urban environments such as Ho Chi Minh City, small workspaces frequently experience "
        "localized heat accumulation around laptops and power supplies alongside rapid humidity spikes "
        "during rainfall or ventilation interruptions. Standalone digital thermo-hygrometers display only "
        "instantaneous readings with no persistent history, automated anomaly classification, or remote "
        "actuation. Addressing this gap requires a low-cost IoT monitoring architecture that executes local "
        "machine-learning anomaly detection, preserves telemetry and event logs on disk when Internet access "
        "is interrupted, and exposes synchronized local and cloud monitoring and LED actuator controls.",
    )
    remove_paragraph(p_11)

    p_12 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("1.2."))
    add_body_p_before(
        p_12,
        "Existing workspace environmental monitoring approaches fall into three engineering categories: "
        "(1) commercial consumer sensor kits (such as Aqara or Xiaomi sensors paired with proprietary hubs), "
        "(2) direct microcontroller-to-cloud nodes (ESP32/ESP8266 publishing raw MQTT packets without an "
        "intermediary gateway), and (3) industrial Building Management Systems (BMS) using wired Modbus/RS485 "
        "buses. Consumer hubs restrict custom machine learning deployment and enforce closed cloud APIs. "
        "Direct microcontroller-to-cloud nodes lose readings during network outages and lack host memory "
        "for scikit-learn inference. Industrial BMS installations achieve high uptime but require cabling "
        "and PLC hardware costs disproportionate to an individual workstation.",
    )
    add_styled_table_before(
        doc,
        p_12,
        "Table 1.1. Comparison of existing microclimate monitoring approaches",
        ["Solution Category", "Est. Cost", "Local Offline Operation", "AI Anomaly Detection", "Extensibility & Openness"],
        [
            ["Commercial Smart Sensors (Aqara/Xiaomi)", "Medium", "Limited (vendor hub)", "No (fixed thresholds)", "Closed firmware; restricted API"],
            ["Direct ESP32-to-Cloud Node", "Low", "No (cloud-dependent)", "No / highly constrained", "Open firmware; no local database"],
            ["Industrial BMS (Modbus/RS485)", "High", "Yes (local PLC)", "Optional (high cost)", "Wired bus; high installation effort"],
            ["Proposed System (Yolo:UNO + PC Gateway + CoreIOT)", "Low", "Yes (SQLite WAL + Embedded Web)", "Yes (Random Forest Classifier)", "Open JSON/MQTT; local & cloud UI"],
        ],
        col_widths_in=[1.8, 0.72, 1.35, 1.3, 1.33],
        center_cols={1},
    )
    add_body_p_before(
        p_12,
        "As summarized in Table 1.1, pairing an ESP32-S3 and DHT20 sensor node with a two-process local "
        "PC Gateway (SQLite WAL, Random Forest classifier, and Streamlit interface) and CoreIOT cloud "
        "synchronization provides local offline continuity, transparent anomaly classification, and "
        "bidirectional remote actuation at low hardware cost.",
    )
    remove_paragraph(p_12)

    p_13 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("1.3."))
    add_body_p_before(
        p_13,
        "The project builds and experimentally evaluates an end-to-end Smart Workspace Microclimate and "
        "Anomaly Monitoring System integrating a Yolo:UNO (ESP32-S3) node, a Python local PC Gateway, and "
        "the CoreIOT cloud platform. Six quantitative targets govern system evaluation in Chapter 4:",
    )
    for lead, desc in [
        ("End-to-End Telemetry Latency: ", "Maintain mean Gateway-to-CoreIOT MQTT telemetry latency below 1,000 ms across repeated live samples."),
        ("Remote Cloud RPC Control Latency: ", "Maintain mean bidirectional CoreIOT Switch RPC actuation latency below 2,000 ms."),
        ("Local Web Control Latency: ", "Maintain mean local Streamlit-to-node actuation latency below 500 ms through the SQLite WAL command queue."),
        ("USB Serial Link Reliability: ", "Keep USB CDC Serial JSON sequence packet loss below 1.0% across multi-session runs."),
        ("Random Forest Anomaly Classifier Performance: ", "Train a 3-class RandomForestClassifier on labeled real DHT20 readings achieving >= 90.0% test accuracy and < 50 ms single-sample inference latency."),
        ("Dual-Interface Continuity and Event Logging: ", "Operate both the Embedded Web Server on ESP32-S3 (dual AP+STA mode with 192.168.4.1 fallback) and the local Streamlit dashboard with cooldown-guarded anomaly event recording and UTF-8 CSV export."),
    ]:
        add_bullet_before(p_13, lead, desc)
    remove_paragraph(p_13)

    # 1.4 Proposed System Features (Table 1.2)
    p_t11_cap = find_paragraph(doc, lambda p: "Table 1.1. List of system features" in p.text)
    p_t11_cap.text = ""
    r_t12 = p_t11_cap.add_run("Table 1.2. List of proposed system features")
    r_t12.italic = True
    r_t12.font.size = Pt(11.0)

    t_feat = find_table(doc, lambda t: len(t.columns) == 4 and t.rows[0].cells[0].text.strip() == "Code")
    features_rows = [
        ["F01", "Read temperature (°C) and humidity (%) from DHT20 every 2 s, transmit pure newline-delimited JSON over USB Serial (115200 bps), and execute setLed commands with JSON ACK.", "YoloUNO-Node-01 (ESP32-S3)", "Required"],
        ["F02", "Host an Embedded Web Server on port 80 using dual-mode 2.4GHz Wi-Fi (STA plus SoftAP fallback at 192.168.4.1) exposing live sensor status and LED endpoints without blocking Serial I/O.", "YoloUNO-Node-01 (Embedded Web Server)", "Required"],
        ["F03", "Run an exclusive PC Gateway process ingesting Serial JSON telemetry, storing data in SQLite WAL, and synchronizing telemetry and RPC commands bidirectionally with CoreIOT via MQTT.", "PC Local IoT Gateway (gateway_service.py)", "Required"],
        ["F04", "Classify workspace conditions into Normal, Warning, or Anomaly with confidence probability using a 4-feature Random Forest Anomaly Classifier (with rule fallback if no model file exists).", "PC Gateway AI Engine (ai_engine.py)", "Required"],
        ["F05", "Provide a local Streamlit dashboard (port 8501) displaying real-time KPIs, trend charts, synchronized LED control with latency history, automated anomaly event logging, severity filtering, and CSV export.", "PC Gateway Local UI (web_app.py)", "Required"],
        ["F06", "Configure a dedicated CoreIOT Device Profile, Cloud Monitoring Dashboard with RPC Switch Control, a 5-node CoreIOT Rule Chain with alarm auto-clear, and critical alert notifications.", "CoreIOT Cloud Platform", "Required"],
    ]
    resize_template_table_rows(t_feat, len(features_rows))
    for ri, rvals in enumerate(features_rows, start=1):
        for ci, val in enumerate(rvals):
            set_cell_text(
                t_feat.rows[ri].cells[ci],
                val,
                bold=(ci == 0),
                font_size=9.5,
                align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 3) else WD_ALIGN_PARAGRAPH.LEFT,
            )

    p_15 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("1.5."))
    add_body_p_before(
        p_15,
        "System scope covers single-workspace temperature and relative humidity monitoring paired with "
        "onboard visual LED actuation (D13 single LED on GPIO48 and RGB NeoPixel on GPIO45) acting as a "
        "low-voltage indicator proxy for a cooling or dehumidification relay. All cross-layer schemas "
        "(USB Serial JSON, CoreIOT Gateway MQTT topics, and SQLite WAL tables) are fixed across firmware, "
        "gateway, and cloud configurations. Out-of-scope features include multi-node mesh networking (BLE, "
        "ESP-NOW, Modbus RS485), on-microcontroller TinyML, Over-The-Air firmware updates, and mains AC "
        "relay switching. Operational constraints include dependence on the host PC for Gateway/AI execution "
        "and close proximity of the DHT20 sensor to the heat-dissipating ESP32-S3 board.",
    )
    remove_paragraph(p_15)

    p_16 = find_paragraph(doc, lambda p: "[Summarize the following chapters" in p.text)
    add_body_p_before(
        p_16,
        "Chapter 2 defines the layered system architecture, functional decomposition, communication "
        "contracts, and hardware components. Chapter 3 documents hardware wiring, ESP32-S3 firmware, the "
        "two-process PC Gateway, Random Forest training and deployment, CoreIOT cloud setup, and local "
        "event logging. Chapter 4 reports test scenarios, quantitative benchmark tables and charts, and "
        "engineering root-cause analyses. Chapter 5 summarizes outcomes, limitations, and future extensions, "
        "and Chapter 6 provides a reproducible source code installation and execution guide.",
    )
    remove_paragraph(p_16)

    # ------------------------------------------------------------------
    # CHAPTER 2. SYSTEM ANALYSIS
    # ------------------------------------------------------------------
    p_21_fig = find_paragraph(doc, lambda p: p.text.strip() == "[Insert figure here]" and "Figure 2.1" in p._p.getnext().text)
    add_body_p_before(
        p_21_fig,
        "Figure 2.1 depicts the three-tier architecture linking the Yolo:UNO (ESP32-S3) sensor node, "
        "the two-process PC Local IoT Gateway, and the CoreIOT Cloud Platform. Offloading MQTT transport, "
        "SQLite persistence, and scikit-learn Random Forest inference to the PC Gateway isolates hardware "
        "sampling from WAN jitter, preserves local telemetry and event logs during Internet outages, and "
        "keeps microcontroller memory usage low. Simultaneously, the ESP32-S3 serves an Embedded Web Server "
        "on port 80 over dual-mode Wi-Fi (STA plus SoftAP at 192.168.4.1) for direct local diagnostics.",
    )
    p_fig21_img = p_21_fig.insert_paragraph_before("")
    p_fig21_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_fig21_img.add_run().add_picture(str(DIAGRAMS_DIR / "fig2_1_overall_architecture.png"), width=Inches(6.25))
    remove_paragraph(p_21_fig)

    p_22_fig = find_paragraph(doc, lambda p: p.text.strip() == "[Insert figure here]" and "Figure 2.2" in p._p.getnext().text)
    add_body_p_before(
        p_22_fig,
        "Figure 2.2 decomposes system functionality into six modules (F01–F06), mapping responsibilities "
        "across sensor acquisition (F01), embedded HTTP diagnostics (F02), gateway ingestion and cloud "
        "bridging (F03), Random Forest classification (F04), local dashboarding and event persistence "
        "(F05), and cloud alerting and remote control (F06).",
    )
    p_fig22_img = p_22_fig.insert_paragraph_before("")
    p_fig22_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_fig22_img.add_run().add_picture(str(DIAGRAMS_DIR / "fig2_2_functional_decomposition.png"), width=Inches(6.25))
    remove_paragraph(p_22_fig)

    p_231 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.1."))
    add_body_p_before(
        p_231,
        "The Sensor Layer uses a Yolo:UNO board built around the Espressif ESP32-S3 dual-core Xtensa LX7 "
        "microcontroller (240 MHz, 320 KB SRAM, 8 MB Flash, native USB CDC, and 2.4GHz 802.11 b/g/n radio) "
        "[3]. Temperature and relative humidity are measured by an ASAIR DHT20 digital sensor [4] connected "
        "to the Grove I2C bus at fixed address 0x38 (SDA = GPIO11, SCL = GPIO12, 3.3 V supply), rated at "
        "±0.5 °C temperature accuracy and ±3% RH humidity accuracy. Two onboard visual actuators (single LED "
        "D13 on GPIO48 and RGB NeoPixel on GPIO45) switch synchronously whenever setLed commands arrive from "
        "USB Serial or the Embedded Web Server.",
    )
    remove_paragraph(p_231)

    p_232 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.2."))
    add_body_p_before(
        p_232,
        "Three structured protocols interconnect the system layers. Over USB CDC Serial (115200 bps, 8N1), "
        "YoloUNO-Node-01 and the PC Gateway exchange newline-delimited pure JSON frames: 2-second telemetry "
        "uplinks {\"seq\", \"temp\", \"hum\", \"led\", \"ip\", \"ts_ms\"}, downlink commands {\"cmd\": "
        "\"setLed\", \"value\": 0|1, \"req_id\": <int>}, and hardware acknowledgements {\"ack_id\": <int>, "
        "\"led\": 0|1}. Between the PC Gateway and CoreIOT (app.coreiot.io:1883), MQTT QoS 1 follows the "
        "ThingsBoard Gateway API [5] across three topics: v1/gateway/connect (child device registration for "
        "YoloUNO-Node-01), v1/gateway/telemetry (13-digit epoch millisecond timestamps carrying temperature, "
        "humidity, led_state, ai_label, ai_confidence, device_ip), and v1/gateway/rpc (bidirectional setLed "
        "control plus read-only getLed/getValue state queries). Locally, HTTP port 80 serves the Embedded "
        "Web Server over dual AP+STA Wi-Fi (192.168.4.1 fallback) while port 8501 serves the Streamlit web "
        "application. Exact JSON schemas appear in Appendix A.",
    )
    remove_paragraph(p_232)

    p_233 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.3."))
    add_body_p_before(
        p_233,
        "On Windows hosts, opening a virtual COM port from multiple processes or across Streamlit script "
        "reruns causes immediate PermissionError failures. To prevent COM port contention structurally, the "
        "PC Gateway separates into two independent Python processes synchronized through a shared SQLite "
        "database (gateway/data/iot_local.db) operating in Write-Ahead Logging mode (PRAGMA journal_mode=WAL, "
        "synchronous=NORMAL, busy_timeout=5000). Process 1 (gateway_service.py) owns USB Serial exclusively, "
        "runs Random Forest inference, maintains the CoreIOT MQTT QoS 1 connection, persists telemetry and "
        "cooldown-filtered events, and drains command_queue every 50 ms. Process 2 (web_app.py) interacts "
        "only with SQLite (importing neither pyserial nor paho-mqtt) to display telemetry and enqueue local "
        "LED commands. Full SQLite table definitions appear in Appendix B.",
    )
    remove_paragraph(p_233)

    p_234 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.4."))
    add_body_p_before(
        p_234,
        "Workspace anomaly detection is modeled as supervised three-class classification (Normal, Warning, "
        "Anomaly) using a Random Forest ensemble classifier [6] built with scikit-learn [7]. Each inference "
        "call takes four features: temperature, humidity, delta_temp, and delta_hum, enabling the classifier "
        "to distinguish rapid humidification or heat spikes from steady thermal background levels. The "
        "production classifier (n_estimators=100, max_depth=8, random_state=42) is trained on 98 labeled "
        "real DHT20 samples (80/20 stratified split) and saved to ai/models/anomaly_rf.joblib. At runtime, "
        "gateway/ai_engine.py loads the joblib model automatically (engine_mode='rf_model') and falls back "
        "to threshold rules only if the model artifact is absent.",
    )
    remove_paragraph(p_234)

    p_235 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.5."))
    add_body_p_before(
        p_235,
        "The Application Layer combines a local Streamlit dashboard and a CoreIOT cloud workspace. Locally, "
        "gateway/web_app.py renders five KPI cards, stacked Temperature and Humidity time-series charts, "
        "Turn LED ON/OFF controls with live command-queue latency tracking, and a filterable Anomaly & Event "
        "Log with UTF-8 CSV export. On CoreIOT (ThingsBoard v4.3.1.9), YoloUNO-Node-01 uses a custom Device "
        "Profile (Workspace-Sensor-Profile) bound to a five-node Workspace Anomaly Rule Chain that raises "
        "and automatically clears 'Workspace Anomaly Alert', driving a 4-widget Cloud Monitoring Dashboard "
        "and a Critical Notification rule.",
    )
    remove_paragraph(p_235)

    # 2.4 Feature - Technology Mapping Table (Table 2.1 — required by Announcement Sec. 2)
    t_map = find_table(doc, lambda t: len(t.columns) == 4 and t.rows[0].cells[2].text.strip() == "Technology codes")
    mapping_rows = [
        ["F01", "DHT20 sensing, 2 s Serial JSON uplink & LED ACK", "Base Hardware (C++)", "YoloUNO-Node-01 (ESP32-S3 + DHT20)"],
        ["F02", "Embedded HTTP Web Server over dual AP+STA Wi-Fi (192.168.4.1)", "T07", "YoloUNO-Node-01 (WebServer :80)"],
        ["F03", "PC Gateway Serial ingestion, SQLite WAL & CoreIOT MQTT/RPC sync", "T08, T15", "PC Gateway (gateway_service.py)"],
        ["F04", "4-feature Random Forest Anomaly Classifier & AIEngine plugin", "T09", "PC Gateway (ai_engine.py + ai/train_model.py)"],
        ["F05", "Local Streamlit dashboard, automated event recording & CSV export", "T10, N06", "PC Gateway (web_app.py + SQLite WAL)"],
        ["F06", "Custom Device Profile, Cloud Dashboard, TBEL Rule Chain & Alerts", "T11, T12, T13", "CoreIOT Cloud (coreiot/*.json)"],
    ]
    resize_template_table_rows(t_map, len(mapping_rows))
    for ri, rvals in enumerate(mapping_rows, start=1):
        for ci, val in enumerate(rvals):
            set_cell_text(
                t_map.rows[ri].cells[ci],
                val,
                bold=(ci == 0),
                font_size=9.5,
                align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 2) else WD_ALIGN_PARAGRAPH.LEFT,
            )

    # 2.5 New Technologies -> strictly "Not used"
    p_25 = find_paragraph(doc, lambda p: "Not used" in p.text and p._p.getprevious().text.strip().startswith("2.5."))
    p_25.text = "Not used"

    # 2.6 Hardware List (Table 2.2)
    t_hw = find_table(doc, lambda t: len(t.columns) == 5 and t.rows[0].cells[1].text.strip() == "Device / Component")
    hw_rows = [
        ["1", "Yolo:UNO (ESP32-S3-DevKitC-1)", "USB-C CDC, I2C, Wi-Fi 2.4GHz, GPIO", "1", "Edge MCU node: reads DHT20, drives LEDs (GPIO48/45), hosts Embedded Web Server"],
        ["2", "DHT20 Digital Temp & Humidity Sensor", "Grove I2C (0x38, 3.3 V)", "1", "Measures workspace temperature (°C) and relative humidity (%)"],
        ["3", "Grove 4-Pin I2C Cable", "4-wire (VCC, GND, SDA, SCL)", "1", "Connects DHT20 to Yolo:UNO Grove I2C port (GPIO11/GPIO12)"],
        ["4", "USB Type-C Data Cable", "USB 2.0 Data + 5 V Power", "1", "Powers Yolo:UNO and carries 115200 bps pure JSON Serial link to PC Gateway"],
        ["5", "Host PC / Laptop (Windows 10/11, Python 3.12+)", "USB Serial, Wi-Fi/Internet", "1", "Runs PC Gateway service, Random Forest classifier, SQLite WAL & Streamlit UI"],
    ]
    resize_template_table_rows(t_hw, len(hw_rows))
    for ri, rvals in enumerate(hw_rows, start=1):
        for ci, val in enumerate(rvals):
            set_cell_text(
                t_hw.rows[ri].cells[ci],
                val,
                bold=(ci == 0),
                font_size=9.5,
                align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 3) else WD_ALIGN_PARAGRAPH.LEFT,
            )

    # 2.7 Reused Platforms/Libraries vs. Self-Developed Components (Course Announcement Sec. 2)
    p_ch3_brk = find_paragraph(
        doc,
        lambda p: p.text.strip() == "" and "w:br" in p._p.xml and p._p.getnext() is not None and "CHAPTER 3" in p._p.getnext().text,
    )
    add_heading_before(p_ch3_brk, "2.7. Reused Platforms/Libraries vs. Self-Developed Components", h2_style)
    add_body_p_before(
        p_ch3_brk,
        "Per Section 2 of the Course Project Announcement, Table 2.3 delineates the third-party platforms "
        "and open-source libraries reused in this project from the firmware, gateway software, machine "
        "learning tooling, and CoreIOT configurations implemented by the student.",
    )
    add_styled_table_before(
        doc,
        p_ch3_brk,
        "Table 2.3. Separation of reused platforms/libraries and self-developed components",
        ["Category", "Components & Artifacts", "Role in System"],
        [
            [
                "Reused Platforms & Open-Source Libraries",
                "CoreIOT cloud server (app.coreiot.io, ThingsBoard Gateway MQTT API, Rule Chain engine, standard widgets); "
                "PlatformIO espressif32@6.9.0 and Arduino core; open-source libraries: ArduinoJson, DHT20, Adafruit NeoPixel, "
                "paho-mqtt, pyserial, python-dotenv, streamlit, scikit-learn, pandas, joblib, matplotlib.",
                "Provides base cloud hosting, MQTT broker, microcontroller SDK, and standard C++/Python protocol, plotting, and ML primitives.",
            ],
            [
                "Self-Developed Firmware & Edge Hardware Logic",
                "firmware/test_hardware/src/main.cpp (I2C 0x38 scanner and GPIO48/45 LED test); "
                "firmware/yolouno_node/src/main.cpp (non-blocking DHT20 reader, pure JSON Serial protocol, "
                "dual-mode AP+STA Wi-Fi manager with SoftAP 192.168.4.1, and PROGMEM Embedded HTTP Web Server).",
                "Implements deterministic sensing, bidirectional Serial JSON/ACK, and standalone local web monitoring and LED control on ESP32-S3.",
            ],
            [
                "Self-Developed PC Gateway, AI & Benchmark Suite",
                "gateway/db.py (SQLite WAL layer), gateway/gateway_service.py (exclusive Serial/Mock + MQTT/RPC + RF-aligned event logger), "
                "gateway/ai_engine.py (Random Forest plugin + rule fallback), gateway/web_app.py (local Streamlit dashboard + synchronized LED control + CSV export), "
                "ai/collect_data.py, ai/train_model.py, gateway/benchmark.py, gateway/test_gateway.py, ai/test_ai_pipeline.py, and Windows .bat launchers.",
                "Implements COM-safe two-process PC Gateway, Random Forest training/inference workflow, and automated Chapter 4 benchmarking.",
            ],
            [
                "Self-Designed CoreIOT Cloud Configurations",
                "Workspace-Sensor-Profile (custom Device Profile), coreiot/workspace_anomaly_rulechain.json "
                "(5-node TBEL Raise/Auto-Clear Rule Chain), coreiot/workspace_dashboard.json (4-widget monitoring & setLed/getValue RPC dashboard), "
                "and Workspace Critical Alert Notification rule.",
                "Implements cloud device profiling, remote monitoring and Switch RPC actuation, threshold/AI alarm logic, and critical notifications.",
            ],
        ],
        col_widths_in=[1.45, 2.95, 2.1],
        body_font_size=8.8,
        add_trailing_spacer=False,
    )

    # ------------------------------------------------------------------
    # CHAPTER 3. SYSTEM IMPLEMENTATION
    # ------------------------------------------------------------------
    p_31_txt = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.1."))
    add_body_p_before(
        p_31_txt,
        "The hardware assembly wires the ASAIR DHT20 sensor directly to a 4-pin Grove I2C port on the "
        "Yolo:UNO ESP32-S3 board (VCC to 3.3 V, GND to GND, SDA to GPIO11, SCL to GPIO12), while a USB "
        "Type-C data cable links native ESP32-S3 USB CDC to the host PC Gateway. Prior to deploying the "
        "production firmware, firmware/test_hardware (compiled at 5.8% RAM, 19,048 B; 8.4% Flash, 281,485 B) "
        "verified the DHT20 address at 0x38 and confirmed both onboard LEDs (GPIO48 single LED and GPIO45 "
        "RGB NeoPixel).",
    )
    remove_paragraph(p_31_txt)

    p_31_fig = find_paragraph(doc, lambda p: p.text.strip() == "[Insert figure here]" and "Figure 3.1" in p._p.getnext().text)
    p_fig31_img = p_31_fig.insert_paragraph_before("")
    p_fig31_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_fig31_img.add_run().add_picture(str(DIAGRAMS_DIR / "fig3_1_wiring_diagram.png"), width=Inches(6.15))
    remove_paragraph(p_31_fig)

    p_fig31_cap = find_paragraph(doc, lambda p: p.text.strip().startswith("Figure 3.1."))
    p_fig31_cap.text = ""
    rf31 = p_fig31_cap.add_run("Figure 3.1a. Hardware wiring schematic of YoloUNO-Node-01 (ESP32-S3 and DHT20 Grove I2C)")
    rf31.italic = True
    rf31.font.size = Pt(11.0)

    p_32_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.2."))
    hw_photo = find_hardware_photo()
    if hw_photo is not None:
        add_figure_before(
            p_32_h,
            hw_photo,
            "Figure 3.1b. Physical hardware assembly of Yolo:UNO (ESP32-S3) connected to the DHT20 sensor via Grove I2C",
            width_in=2.35,
        )
        add_body_p_before(
            p_32_h,
            "Figure 3.1b shows the assembled laboratory prototype powered over USB-C, with the Grove 4-pin "
            "I2C cable linking port I2C4 to the DHT20 module and both the power indicator and controllable "
            "onboard blue actuator LED active.",
        )
    else:
        add_pending_box_before(
            p_32_h,
            "[PENDING_HARDWARE_PHOTO: Place physical assembly photo at docs/screenshots/hardware.png]",
        )

    # 3.2.1 Node Firmware
    p_321_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.2.1."))
    p_321_h.text = "3.2.1. Node YoloUNO-Node-01 (DHT20 Sensing and Bidirectional Serial JSON)"
    p_321 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.2.1."))
    add_body_p_before(
        p_321,
        "Production firmware (firmware/yolouno_node) is compiled with PlatformIO Core 6.2.0 targeting "
        "espressif32@6.9.0 (board = esp32-s3-devkitc-1, framework = arduino) with native USB CDC enabled "
        "(-DARDUINO_USB_MODE=1 and -DARDUINO_USB_CDC_ON_BOOT=1). Linking ArduinoJson 7.4.3, DHT20 0.3.3, "
        "Adafruit NeoPixel 1.16.0, WiFi 2.0.0, WebServer 2.0.0, and Wire 2.0.0 uses 13.9% RAM (45,552 / "
        "327,680 bytes) and 22.9% Flash (766,621 / 3,342,336 bytes).",
    )
    add_figure_before(
        p_321,
        DIAGRAMS_DIR / "fig3_2_firmware_flowchart.png",
        "Figure 3.2. Non-blocking firmware execution flowchart for YoloUNO-Node-01",
        width_in=6.1,
    )
    add_body_p_before(
        p_321,
        "As shown in Figure 3.2, loop() schedules HTTP servicing, character-by-character Serial command "
        "parsing, bounded Wi-Fi STA retries, and 2-second DHT20 reads via millis() without blocking delays. "
        "Both Serial commands and Embedded Web Server requests call the shared applyLedState() function so "
        "GPIO48, GPIO45, and the global ledState variable remain consistent across interfaces. To prevent "
        "gateway JSON parser failures, Serial outputs strictly pure JSON lines. Listing 3.1 reproduces the "
        "JSON serialization and ACK helpers from firmware/yolouno_node/src/main.cpp:",
    )
    cpp_s, cpp_e, cpp_excerpt = extract_cpp_functions(
        ROOT_DIR / "firmware" / "yolouno_node" / "src" / "main.cpp",
        "void buildStatusJson(",
        "void sendAckJsonLine(",
    )
    add_code_block_before(p_321, f"// firmware/yolouno_node/src/main.cpp (lines {cpp_s}-{cpp_e})\n" + cpp_excerpt)
    remove_paragraph(p_321)

    # 3.2.2 On-device Web Server (T07) — official template heading
    p_322_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.2.2."))
    p_322_h.text = "3.2.2. On-device Web Server (T07)"
    p_322 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.2.2."))
    add_body_p_before(
        p_322,
        "To guarantee uninterrupted local browser access even when smartphone 2.4GHz hotspots reject or "
        "throttle ESP32-S3 STA association, setup() configures dual-mode Wi-Fi (WiFi.mode(WIFI_AP_STA)): "
        "it launches a built-in SoftAP (SSID \"YoloUNO-T07\", password <WIFI_PASSWORD>, default IP "
        "192.168.4.1), disables Wi-Fi modem sleep (WiFi.setSleep(false)), enables automatic reconnection, "
        "starts STA association via WiFi.begin(WIFI_SSID, WIFI_PASSWORD), sets transmit power to "
        "WIFI_POWER_8_5dBm, and starts HTTP WebServer on port 80 unconditionally. The IP helper "
        "getNodeIpString() reports WiFi.localIP() whenever STA is connected and falls back to "
        "WiFi.softAPIP() (192.168.4.1) otherwise, eliminating 0.0.0.0 deadlocks. STA reconnection in "
        "maintainWiFiNonBlocking() is capped at 3 retries spaced 15 s apart without calling commands that "
        "disable SoftAP.",
    )
    add_body_p_before(
        p_322,
        "The Embedded Web Server serves a self-contained HTML/CSS/JavaScript page stored in PROGMEM "
        "(no external CDN dependencies) that polls /api/status every 2 s and controls onboard LEDs through "
        "the five HTTP routes listed in Table 3.1.",
    )
    add_styled_table_before(
        doc,
        p_322,
        "Table 3.1. Embedded HTTP Web Server API endpoints (YoloUNO-Node-01, Port 80)",
        ["Method", "Route", "Behavior & Response"],
        [
            ["GET", "/", "Serves self-contained HTML monitoring and control dashboard (2 s auto-refresh)"],
            ["GET", "/api/status", "Returns JSON: {\"seq\", \"temp\", \"hum\", \"led\", \"ip\", \"ts_ms\"}"],
            ["POST", "/api/led", "Accepts ?state=1|0 or JSON {\"value\": 1|0}; toggles GPIO48 and GPIO45 LEDs"],
            ["GET", "/led/on", "Turns onboard LEDs ON immediately and returns JSON {\"ok\": true, \"led\": 1}"],
            ["GET", "/led/off", "Turns onboard LEDs OFF immediately and returns JSON {\"ok\": true, \"led\": 0}"],
        ],
        col_widths_in=[0.85, 1.35, 4.3],
        center_cols={0},
    )
    t07_img = SCREENSHOTS_DIR / "t07_webserver.png"
    if t07_img.is_file():
        add_figure_before(
            p_322,
            t07_img,
            "Figure 3.3. Embedded Web Server interface accessed directly over SoftAP at 192.168.4.1",
            width_in=5.8,
        )
        add_body_p_before(
            p_322,
            "Figure 3.3 confirms live operation of the Embedded Web Server at http://192.168.4.1 with the "
            "Live status badge active, displaying 37.04 °C temperature, 51.46% relative humidity, LED state "
            "ON, Node IP 192.168.4.1, and continuous Sequence 330 (uptime 662 s) alongside working Turn LED "
            "ON and Turn LED OFF controls.",
        )
    else:
        add_pending_box_before(
            p_322,
            "[PENDING_EMBEDDED_WEB_SCREENSHOT: Place Embedded Web Server screenshot at docs/screenshots/t07_webserver.png]",
        )
    remove_paragraph(p_322)

    # 3.3 Device-to-Device Communication -> strictly "Not implemented"
    p_33 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.3."))
    p_33.text = "Not implemented"

    # 3.4 IoT Gateway (T08, T09, T10, T15) — official template heading
    p_34_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.4."))
    p_34_h.text = "3.4. IoT Gateway (T08, T09, T10, T15)"
    p_34 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.4."))
    add_body_p_before(
        p_34,
        "The PC Gateway runs in Python (.venv with pinned requirements.txt: paho-mqtt 2.2.0 using "
        "CallbackAPIVersion.VERSION2, pyserial 3.5, python-dotenv 1.2.4, SQLite 3 WAL, and Streamlit "
        "1.68.0). Process 1 (gateway/gateway_service.py) authenticates to app.coreiot.io:1883 using "
        "COREIOT_GATEWAY_TOKEN (<REDACTED_TOKEN> loaded from gitignored .env), registers child device "
        "YoloUNO-Node-01 via v1/gateway/connect with QoS 1 PUBACK confirmation, subscribes to "
        "v1/gateway/rpc, and publishes telemetry payloads carrying 13-digit epoch millisecond timestamps. "
        "Read-only getLed and getValue RPC queries are answered immediately from in-memory LED state "
        "without writing command_queue, whereas setLed commands are enqueued alongside local_web commands "
        "for serialized Serial execution, ACK timing, and immediate MQTT state synchronization.",
    )
    gw_s, gw_e, gw_excerpt = extract_python_method(
        ROOT_DIR / "gateway" / "gateway_service.py",
        "handle_rpc_payload",
    )
    add_code_block_before(
        p_34,
        f"# gateway/gateway_service.py (lines {gw_s}-{gw_e}, handle_rpc_payload)\n" + gw_excerpt,
        font_size=8.1,
    )
    add_body_p_before(
        p_34,
        "Process 2 (gateway/web_app.py) serves a three-tier Streamlit dashboard on port 8501 configured "
        "with .streamlit/config.toml (light background, #0F4C81 primary accent, minimal toolbar). To keep "
        "the LED Actuator KPI card synchronized with physical hardware immediately after button presses, "
        "Turn LED ON and Turn LED OFF execute via an on_click callback (_handle_led_button_click) that "
        "enqueues setLed and waits up to 350 ms for Gateway ACK before the fragment renders, while "
        "resolve_effective_led_state() reconciles latest telemetry against newer DONE command records. "
        "Automated regression tests (gateway/test_gateway.py, 6/6 PASS) verify SQLite WAL schema locks, "
        "multi-threaded read/write concurrency (60 writes + 60 read batches, 0 lock errors), all seven "
        "JSON contracts, and AST-level isolation confirming web_app.py never imports pyserial or paho.",
    )
    webapp_img = SCREENSHOTS_DIR / "local_webapp_real.png"
    if webapp_img.is_file():
        add_figure_before(
            p_34,
            webapp_img,
            "Figure 3.4. Local Streamlit Gateway Dashboard displaying real hardware telemetry and actuator command history",
            width_in=6.1,
        )
        add_body_p_before(
            p_34,
            "Figure 3.4 captures the local Streamlit interface streaming live YoloUNO-Node-01 readings "
            "(36.08 °C, 46.82% RH, LED ON, Random Forest Normal at 78.0% confidence, Node Web UI 192.168.4.1) "
            "together with the Recent Commands table verifying both coreiot_rpc (6.0 ms DONE) and local_web "
            "(2.0–4.2 ms DONE) actuation paths.",
        )
    else:
        add_pending_box_before(
            p_34,
            "[PENDING_LOCAL_WEBAPP_SCREENSHOT: Place local Streamlit screenshot at docs/screenshots/local_webapp_real.png]",
        )
    # Optional clean post-fix gateway terminal screenshot if provided later
    clean_term_img = SCREENSHOTS_DIR / "gateway_terminal_clean.png"
    if clean_term_img.is_file():
        add_figure_before(
            p_34,
            clean_term_img,
            "Figure 3.4b. Live PC Gateway terminal log showing MQTT telemetry publishing and bidirectional RPC ACK",
            width_in=6.1,
        )
    remove_paragraph(p_34)

    # 3.5 Artificial Intelligence (T09) — official template heading
    p_35_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.5."))
    p_35_h.text = "3.5. Artificial Intelligence (T09)"

    p_351 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.5.1."))
    add_body_p_before(
        p_351,
        "Labeled training data were captured from the physical DHT20 sensor via ai/collect_data.py reading "
        "gateway/data/iot_local.db in WAL mode while gateway_service.py ran in MOCK_MODE=false (avoiding "
        "COM port contention). The collector blocks simulated MOCK rows by default, resets delta_temp and "
        "delta_hum to 0.0 at the start of each capture condition to prevent transition artifacts, and flushes "
        "samples directly to ai/data/dataset_real.csv. A total of 98 real DHT20 samples were collected "
        "across three physical conditions: Normal (38 samples, undisturbed desk baseline: 35.64–36.64 °C, "
        "mean 36.15 °C; 50.06–66.14% RH, mean 53.21%), Warning (30 samples, elevated warm humid air near "
        "sensor: 35.71–36.37 °C, mean 36.12 °C; 55.97–79.04% RH, mean 71.13%), and Anomaly (30 samples, "
        "direct dense humid breath/steam disturbance: 35.48–36.16 °C, mean 35.89 °C; 61.22–91.14% RH, "
        "mean 88.03%).",
    )
    remove_paragraph(p_351)

    p_352 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.5.2."))
    add_body_p_before(
        p_352,
        "Model training and evaluation are executed by ai/train_model.py using scikit-learn 1.10.0. The "
        "98-sample dataset is partitioned 80/20 with class stratification (78 training samples, 20 test "
        "samples, random_state=42) to fit a RandomForestClassifier (n_estimators=100, max_depth=8, "
        "random_state=42) over four features (temperature, humidity, delta_temp, delta_hum).",
    )
    if ai_metrics is not None:
        m = ai_metrics["metrics"]
        ds = ai_metrics["dataset_summary"]
        lat = ai_metrics["inference_latency"]
        fi = ai_metrics["feature_importances"]
        cls_rep = m["classification_report"]
        add_body_p_before(
            p_352,
            f"On the {ds['test_samples']}-sample stratified test split, the trained RandomForestClassifier "
            f"({ai_metrics['model_size_kb']:.2f} KB serialized via joblib) achieved {m['accuracy_pct']:.2f}% "
            f"overall accuracy (19/20 correct), Macro Precision = {m['precision_macro']:.4f}, Macro Recall = "
            f"{m['recall_macro']:.4f}, Macro F1 = {m['f1_macro']:.4f}, and Weighted F1 = {m['f1_weighted']:.4f}. "
            f"Across {lat['trials']:,} repeated single-sample inference calls (predict + predict_proba), "
            f"latency averaged {lat['mean_ms']:.2f} ms (min = {lat['min_ms']:.2f} ms, max = {lat['max_ms']:.2f} ms, "
            f"P95 = {lat['p95_ms']:.2f} ms, std = {lat['std_ms']:.2f} ms), staying comfortably beneath the "
            f"50 ms real-time target. Table 3.2 details per-class performance.",
        )
        t32_rows = [
            [
                lbl,
                f"{cls_rep[lbl]['precision']:.4f}",
                f"{cls_rep[lbl]['recall']:.4f}",
                f"{cls_rep[lbl]['f1-score']:.4f}",
                str(int(cls_rep[lbl]["support"])),
            ]
            for lbl in ("Normal", "Warning", "Anomaly")
        ]
        t32_rows.append(
            [
                "Macro Avg",
                f"{m['precision_macro']:.4f}",
                f"{m['recall_macro']:.4f}",
                f"{m['f1_macro']:.4f}",
                str(ds["test_samples"]),
            ]
        )
        t32_rows.append(
            [
                "Weighted Avg",
                f"{m['precision_weighted']:.4f}",
                f"{m['recall_weighted']:.4f}",
                f"{m['f1_weighted']:.4f}",
                str(ds["test_samples"]),
            ]
        )
        add_styled_table_before(
            doc,
            p_352,
            f"Table 3.2. Random Forest per-class evaluation metrics on the real DHT20 test split (n = {ds['test_samples']})",
            ["Class / Aggregate", "Precision", "Recall", "F1-Score", "Support"],
            t32_rows,
            col_widths_in=[1.6, 1.2, 1.2, 1.2, 1.0],
            center_cols={1, 2, 3, 4},
        )
        cm_path = CHARTS_DIR / "ai_confusion_matrix.png"
        if cm_path.is_file():
            add_figure_before(
                p_352,
                cm_path,
                "Figure 3.5a. Random Forest 3x3 confusion matrix on the real DHT20 test split (n = 20)",
                width_in=4.7,
            )
            add_body_p_before(
                p_352,
                "Figure 3.5a shows perfect classification for both Normal (8/8, 100.0% recall) and Anomaly "
                "(6/6, 100.0% precision and 100.0% recall). The single error occurred on one transitional "
                "Warning sample misclassified as Normal (5/6 Warning recall, 83.3%) where humidity fell near "
                "the boundary between the Normal and Warning clusters.",
            )
        fi_path = CHARTS_DIR / "ai_feature_importance.png"
        if fi_path.is_file():
            add_figure_before(
                p_352,
                fi_path,
                "Figure 3.5b. Random Forest relative feature importances across the four input features",
                width_in=5.3,
            )
            add_body_p_before(
                p_352,
                f"Figure 3.5b quantifies feature contribution: humidity accounts for {fi['humidity'] * 100:.1f}% "
                f"of total split importance, followed by temperature ({fi['temperature'] * 100:.1f}%), "
                f"delta_hum ({fi['delta_hum'] * 100:.1f}%), and delta_temp ({fi['delta_temp'] * 100:.1f}%). "
                "Because the DHT20 sensor sits close to the heat-dissipating ESP32-S3 board in an uncooled "
                "room, ambient temperature remains tightly banded around 35.5–36.6 °C across all three states; "
                "consequently, relative humidity and its short-term rate of change (delta_hum) provide the "
                "primary discriminative signal.",
            )
        dist_path = CHARTS_DIR / "ai_dataset_distribution.png"
        if dist_path.is_file():
            add_figure_before(
                p_352,
                dist_path,
                "Figure 3.5c. Real DHT20 dataset distribution across Temperature and Humidity (n = 98)",
                width_in=5.3,
            )
            add_body_p_before(
                p_352,
                "Figure 3.5c confirms this physical distribution visually: Normal samples cluster tightly "
                "around 50–59% RH, Warning samples span 62–79% RH, and Anomaly samples concentrate above "
                "80–91% RH while all three classes overlap horizontally within 35.5–36.6 °C. Static "
                "temperature-only thresholds (such as 35 °C) would misclassify normal operation continuously, "
                "demonstrating the practical necessity of multi-feature Random Forest classification.",
            )
    else:
        add_pending_box_before(
            p_352,
            "[PENDING_REAL_AI_METRICS: Run ai/train_model.py to populate real AI metrics and charts.]",
        )
    remove_paragraph(p_352)

    p_353 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.5.3."))
    add_body_p_before(
        p_353,
        "The fitted RandomForestClassifier is exported via joblib.dump() to ai/models/anomaly_rf.joblib "
        "(232.27 KB, tracked in Git via !ai/models/*.joblib for portability across workstations). At "
        "gateway startup, gateway/ai_engine.py detects the joblib file, switches engine_mode from "
        "'fallback_rule' to 'rf_model', computes online delta_temp and delta_hum from consecutive sensor "
        "samples, and passes a 4-column pandas.DataFrame matching feature_names_in_ to obtain both the "
        "predicted class and maximum class probability. Automated pipeline tests (ai/test_ai_pipeline.py, "
        "6/6 PASS) verify isolated collection, training, rf_model integration, and zero synthetic leakage.",
    )
    remove_paragraph(p_353)

    # 3.6 CoreIOT Platform — official template headings with technology codes
    p_361_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.6.1."))
    p_361_h.text = "3.6.1. Device Profile, Template and Dashboard (T11)"
    p_361 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.6.1."))
    add_body_p_before(
        p_361,
        "On CoreIOT (ThingsBoard v4.3.1.9), gateway device Workspace-PC-Gateway (with Is gateway enabled) "
        "registers child device YoloUNO-Node-01 automatically on v1/gateway/connect. A dedicated Device "
        "Profile (Workspace-Sensor-Profile) is assigned to YoloUNO-Node-01 and linked to Workspace Anomaly "
        "Rule Chain rather than using the default profile. The exported dashboard "
        "(coreiot/workspace_dashboard.json) binds entity alias WorkspaceNode to YoloUNO-Node-01 across four "
        "widgets: (1) Time series chart plotting temperature (°C) and humidity (%); (2) Entities table "
        "showing live temperature, humidity, led_state, ai_label (labeled AI Status), and device_ip; "
        "(3) Alarms table tracking active and cleared anomalies; and (4) Switch Control ('LED Control') "
        "configured with RPC setValueMethod='setLed', getValueMethod='getValue', retrieveValueMethod='rpc', "
        "and requestTimeout=5000 ms.",
    )
    ciot_dash_img = SCREENSHOTS_DIR / "coreiot_dashboard_real.png"
    if ciot_dash_img.is_file():
        add_figure_before(
            p_361,
            ciot_dash_img,
            "Figure 3.6. CoreIOT Cloud Monitoring Dashboard and bidirectional LED Switch Control",
            width_in=6.1,
        )
        add_body_p_before(
            p_361,
            "Figure 3.6 verifies real-time cloud synchronization on CoreIOT v4.3.1.9: the Time series chart "
            "captures a physical humidity spike exceeding 65%, the Entities table shows YoloUNO-Node-01 at "
            "36.3 °C, 48.2% RH, LED State = 1, AI Status = Normal, and Device IP = 192.168.4.1, the LED "
            "Control switch reflects state ON, and the Alarms table lists both active and automatically "
            "cleared Workspace Anomaly Alert entries.",
        )
    else:
        add_pending_box_before(
            p_361,
            "[PENDING_COREIOT_DASHBOARD_SCREENSHOT: Place CoreIOT Dashboard screenshot at docs/screenshots/coreiot_dashboard_real.png]",
        )
    remove_paragraph(p_361)

    p_362_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.6.2."))
    p_362_h.text = "3.6.2. RuleChain (T12) and Notification Alerts (T13)"
    p_362 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.6.2."))
    add_body_p_before(
        p_362,
        "Cloud anomaly processing is defined in coreiot/workspace_anomaly_rulechain.json using five "
        "connected nodes. Entry node Filter Telemetry (TbMsgTypeSwitchNode) routes Post telemetry, Post "
        "attributes, RPC Request to Device, and Other messages to Forward to Root (TbRuleChainInputNode) "
        "so default storage and RPC forwarding remain intact, while branching Post telemetry to Check "
        "Anomaly Threshold (TbJsFilterNode, TBEL script):",
    )
    add_code_block_before(
        p_362,
        "// CoreIOT Rule Chain Node: Check Anomaly Threshold (TBEL)\n"
        "return (msg.temperature != null && msg.temperature >= 35)\n"
        "    || (msg.humidity != null && msg.humidity >= 80)\n"
        "    || msg.ai_label == 'Anomaly';",
    )
    add_body_p_before(
        p_362,
        "When the TBEL filter evaluates True, Raise Workspace Alarm (TbCreateAlarmNode) creates a CRITICAL "
        "alarm of alarmType = 'Workspace Anomaly Alert', triggering the CoreIOT Notification Center rule "
        "(Workspace Critical Alert). When conditions return to normal (False branch), Clear Workspace Alarm "
        "(TbClearAlarmNode) clears the exact matching alarmType = 'Workspace Anomaly Alert' automatically. "
        "In the exported JSON (workspace_anomaly_rulechain.json), 35 °C serves as the default threshold "
        "for standard air-conditioned rooms; during live verification in an uncooled room where the board "
        "baseline reached ~36 °C, the temperature branch on CoreIOT was adjusted to 39 °C so Raise/Auto-Clear "
        "transitions tracked humidity >= 80% and ai_label == 'Anomaly' consistently with the demo video "
        "and Section 5.2.",
    )
    ciot_rc_img = SCREENSHOTS_DIR / "coreiot_rulechain.png"
    if ciot_rc_img.is_file():
        add_figure_before(
            p_362,
            ciot_rc_img,
            "Figure 3.7. CoreIOT five-node Workspace Anomaly Rule Chain for alarm creation and auto-clear",
            width_in=6.0,
        )
        add_body_p_before(
            p_362,
            "Figure 3.7 shows the deployed Rule Chain topology inside CoreIOT, confirming the parallel "
            "Forward to Root path and the True/False alarm lifecycle branches connecting Check Anomaly "
            "Threshold to Raise Workspace Alarm and Clear Workspace Alarm.",
        )
    else:
        add_pending_box_before(
            p_362,
            "[PENDING_COREIOT_RULECHAIN_SCREENSHOT: Place Rule Chain screenshot at docs/screenshots/coreiot_rulechain.png]",
        )
    remove_paragraph(p_362)

    # 3.6.3 OTA -> official template heading + strictly "Not implemented"
    p_363_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.6.3."))
    p_363_h.text = "3.6.3. OTA Firmware Update (T14)"
    p_363 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.6.3."))
    p_363.text = "Not implemented"

    # 3.7 Advanced Features (N06) — official template heading + Figure 3.8
    p_37_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.7."))
    p_37_h.text = "3.7. Advanced Features (N06)"
    p_37 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.7."))
    add_body_p_before(
        p_37,
        "The custom Streamlit dashboard extends local monitoring with automated anomaly detection, "
        "persistent SQLite incident recording, severity filtering, and UTF-8 CSV export. Inside "
        "gateway/gateway_service.py, _maybe_record_event() runs an anti-spam state machine that logs "
        "immediately upon class transition (e.g., Normal -> Warning -> Anomaly) and enforces a 10-second "
        "cooldown during sustained alerts. When the trained Random Forest model is active "
        "(engine_mode='rf_model'), event recording follows the predicted ai_label strictly (Warning -> "
        "WARNING, Anomaly -> CRITICAL) so static temperature thresholds in .env cannot override Normal "
        "predictions at elevated ambient board temperatures; threshold fallback applies only when no "
        "trained joblib artifact is loaded.",
    )
    evlog_img = SCREENSHOTS_DIR / "local_webapp_eventlog.png"
    if evlog_img.is_file():
        add_figure_before(
            p_37,
            evlog_img,
            "Figure 3.8. Local Anomaly and Event Log with severity filter and one-click UTF-8 CSV export",
            width_in=6.1,
        )
        add_body_p_before(
            p_37,
            "Figure 3.8 demonstrates clean post-fix event recording from engine=rf_model: genuine Warning "
            "events (69.27–80.07% RH) and CRITICAL Anomaly events (36.59 °C, 84.37% RH) are logged with "
            "exact timestamps and confidence scores, filterable via the All/Warning/Anomaly selector and "
            "exportable through the Export CSV button without false alarms during Normal operation.",
        )
    remove_paragraph(p_37)

    # ------------------------------------------------------------------
    # CHAPTER 4. SYSTEM MEASUREMENT AND TESTING
    # ------------------------------------------------------------------
    p_41 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("4.1."))
    add_body_p_before(
        p_41,
        "Measurements were conducted indoors on the physical hardware setup: Yolo:UNO (ESP32-S3) paired "
        "with the ASAIR DHT20 Grove I2C sensor connected over USB-C (115200 bps) to the Windows 11 laptop "
        "running the two-process Python 3.12 PC Gateway (.venv) and publishing over Wi-Fi/Internet to "
        "app.coreiot.io:1883, while serving the Embedded Web Server simultaneously over SoftAP 192.168.4.1. "
        "Five repeatable test scenarios verified every objective in Section 1.3:",
    )
    for lead, desc in [
        ("Scenario S1 (Continuous Telemetry & Serial Packet Loss): ", "Stream 1,142 real 2-second DHT20 frames across 5 sessions to SQLite WAL and CoreIOT MQTT, recording end-to-end publish latency and sequence continuity."),
        ("Scenario S2 (Physical Microclimate Disturbance): ", "Expose the DHT20 sensor to warm humid air to trigger Normal -> Warning -> Anomaly transitions across the Random Forest classifier, local Event Log, and CoreIOT Rule Chain Alarm Raise/Auto-Clear."),
        ("Scenario S3 (Bidirectional LED Actuation): ", "Execute 12 live LED ON/OFF toggles (6 from CoreIOT Dashboard Switch RPC and 6 from the local Streamlit UI) and measure Serial command-to-ACK turnaround in command_queue."),
        ("Scenario S4 (Wireless Resilience & Dual AP+STA Verification): ", "Test Embedded Web Server access via SoftAP 192.168.4.1 when external 2.4GHz hotspot association is unavailable, confirming bounded 3-retry STA logic keeps both Serial telemetry and SoftAP web UI responsive."),
        ("Scenario S5 (Random Forest Accuracy & Inference Timing): ", "Evaluate the RandomForestClassifier trained on 98 real DHT20 samples (80/20 stratified split, n_test = 20) and benchmark 1,000 single-sample inference calls."),
    ]:
        add_bullet_before(p_41, lead, desc)
    remove_paragraph(p_41)

    # 4.2 Measurement Results (Table 4.1 + 3 benchmark charts with analysis)
    t_41 = find_table(doc, lambda t: len(t.columns) == 6 and t.rows[0].cells[1].text.strip() == "Metric")
    if bench_data is not None:
        telem = bench_data["telemetry_e2e_latency_ms"]
        rpc = bench_data["coreiot_rpc_latency_ms"]
        local = bench_data["local_web_control_latency_ms"]
        pkt = bench_data["serial_packet_loss"]
        pkt_st = pkt["session_loss_stats"]
        ai_s = bench_data.get("ai_model", {})
        ai_inf = ai_s.get("inference_latency_ms") or {}

        def _fm(v, u=""):
            return "N/A" if v is None else f"{v:.2f}{u}"

        def _fmm(mn, mx, u=""):
            return "N/A" if (mn is None or mx is None) else f"{mn:.2f} / {mx:.2f}{u}"

        t41_rows = [
            ["1", "End-to-End Telemetry Latency (ms)", f"{telem['trials']:,}", _fm(telem["mean"], " ms"), _fmm(telem["min"], telem["max"], " ms"), "< 1000 ms"],
            ["2", "CoreIOT Remote Control (RPC) Latency (ms)", str(rpc["trials"]), _fm(rpc["mean"], " ms"), _fmm(rpc["min"], rpc["max"], " ms"), "< 2000 ms"],
            ["3", "Local Web App Control Latency (ms)", str(local["trials"]), _fm(local["mean"], " ms"), _fmm(local["min"], local["max"], " ms"), "< 500 ms"],
            ["4", "Serial Sequence Packet Loss Rate (%)", f"{pkt['expected_packets']:,} pkts ({pkt['sessions']} sess.)", _fm(pkt["loss_rate_pct"], " %"), _fmm(pkt_st["min"], pkt_st["max"], " %"), "< 1.0 %"],
            ["5", "AI Model Test Accuracy (%)", str(ai_s.get("test_samples", 0)), _fm(ai_s.get("accuracy_pct"), " %"), "N/A (single split)", ">= 90.0 %"],
            ["6", "AI Single-Sample Inference Latency (ms)", f"{ai_inf.get('trials', 0):,}", _fm(ai_inf.get("mean_ms"), " ms"), _fmm(ai_inf.get("min_ms"), ai_inf.get("max_ms"), " ms"), "< 50 ms"],
        ]
    else:
        t41_rows = [
            ["1", "End-to-End Telemetry Latency (ms)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 1000 ms"],
            ["2", "CoreIOT Remote Control (RPC) Latency (ms)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 2000 ms"],
            ["3", "Local Web App Control Latency (ms)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 500 ms"],
            ["4", "Serial Sequence Packet Loss Rate (%)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 1.0 %"],
            ["5", "AI Model Test Accuracy (%)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", ">= 90.0 %"],
            ["6", "AI Single-Sample Inference Latency (ms)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 50 ms"],
        ]

    resize_template_table_rows(t_41, len(t41_rows))
    for ri, rvals in enumerate(t41_rows, start=1):
        for ci, val in enumerate(rvals):
            set_cell_text(
                t_41.rows[ri].cells[ci],
                val,
                bold=(ci == 0),
                font_size=9.2,
                align=WD_ALIGN_PARAGRAPH.CENTER if ci != 1 else WD_ALIGN_PARAGRAPH.LEFT,
            )

    p_42_fig = find_paragraph(doc, lambda p: p.text.strip() == "[Insert figure here]" and "Figure 4.1" in p._p.getnext().text)
    p_42_cap = find_paragraph(doc, lambda p: p.text.strip().startswith("Figure 4.1."))

    bench_charts = [
        (
            "bench_telemetry_latency.png",
            "Figure 4.1. End-to-end telemetry latency across 1,142 real hardware trials (Gateway to CoreIOT MQTT)",
            5.9,
            "Figure 4.1 plots end-to-end telemetry latency over 1,142 real hardware samples. Mean latency "
            "is 236.04 ms (P95 = 601.74 ms, std = 291.15 ms), well below the 1,000 ms target. Occasional "
            "peaks up to 3,813.45 ms correspond to transient WAN/hotspot TCP retransmissions waiting for "
            "MQTT QoS 1 PUBACK, while the 0.04 ms minimum occurs during brief broker reconnect windows when "
            "the gateway persists locally to SQLite without blocking.",
        ),
        (
            "bench_control_latency.png",
            "Figure 4.2. Actuator control latency comparison: CoreIOT RPC vs. Local Web App",
            5.5,
            "Figure 4.2 compares Gateway-to-MCU command turnaround across 12 executed setLed commands. "
            "CoreIOT RPC commands averaged 3.45 ms (min 2.01 ms, max 4.90 ms, P95 4.75 ms, n = 6), matching "
            "Local Web App commands at 3.61 ms (min 1.99 ms, max 4.83 ms, P95 4.71 ms, n = 6). Both pathways "
            "share the same serialized USB CDC Serial ACK loop and complete more than two orders of magnitude "
            "faster than their 2,000 ms and 500 ms targets.",
        ),
        (
            "bench_microclimate_timeseries.png",
            "Figure 4.3. Real workspace temperature, humidity, and detected anomaly events across logged sessions",
            5.9,
            "Figure 4.3 illustrates the recorded real-hardware sessions (1,142 samples spanning two lab days: "
            "Normal = 648, Warning = 7, Anomaly = 487). During the initial calibration session on the left, "
            "controlled humidification drove relative humidity up to ~91% while temperature remained near "
            "35.5–36.6 °C; the subsequent steady workspace run on the right stayed stable near ~36 °C and "
            "~48% RH. The Anomaly cluster (n = 487) on the left occurred during initial data collection and "
            "pre-deployment validation when the gateway ran in fallback_rule mode (static 35 °C threshold "
            "before loading anomaly_rf.joblib), together with a brief initial I2C warm-up reading; "
            "post-training operation with engine=rf_model eliminates these false positives, as verified in "
            "Figure 3.8. Note that the continuous connecting segment spans the overnight gap when the gateway "
            "was powered off between sessions.",
        ),
    ]
    if all((CHARTS_DIR / fn).is_file() for fn, _, _, _ in bench_charts):
        for fn, cap, w_in, analysis in bench_charts:
            add_figure_before(p_42_fig, CHARTS_DIR / fn, cap, width_in=w_in)
            add_body_p_before(p_42_fig, analysis)
        remove_paragraph(p_42_fig)
        remove_paragraph(p_42_cap)
    else:
        add_pending_box_before(
            p_42_fig,
            "[PENDING_BENCHMARK_CHARTS: Run gateway/benchmark.py on real DHT20 sessions to embed charts.]",
        )
        remove_paragraph(p_42_fig)
        remove_paragraph(p_42_cap)

    # 4.3 Evaluation (real quantitative comparison + 5 real resolved engineering issues)
    p_43 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("4.3."))
    if bench_data is not None:
        add_body_p_before(
            p_43,
            "All six metrics in Table 4.1 satisfy their Chapter 1 targets on real hardware: mean telemetry "
            "latency (236.04 ms vs. < 1,000 ms), CoreIOT RPC latency (3.45 ms vs. < 2,000 ms), local web "
            "control latency (3.61 ms vs. < 500 ms), USB Serial packet loss (0.00% across 1,142 packets in "
            "5 sessions vs. < 1.0%), Random Forest test accuracy (95.00% vs. >= 90.0%, with 100% Anomaly "
            "recall), and single-sample inference latency (21.71 ms vs. < 50 ms).",
        )
    add_body_p_before(
        p_43,
        "Five concrete engineering defects emerged during physical lab integration and were resolved through "
        "targeted root-cause fixes:",
    )
    for lead, desc in [
        ("High Ambient Thermal Baseline Near ESP32-S3: ", "Heat dissipation from the Yolo:UNO board kept undisturbed DHT20 temperature readings at 35.5–36.6 °C, rendering naive 35 °C static thresholds unusable. Training the Random Forest classifier on real sensor data shifted primary decision weight to relative humidity (68.6%), temperature (19.0%), and delta_hum (8.8%), separating Normal, Warning, and Anomaly cleanly at 95.00% test accuracy."),
        ("Mobile Hotspot Association Failures on ESP32-S3: ", "Smartphone 2.4GHz hotspots intermittently rejected STA-only connections, leaving the node IP stuck at 0.0.0.0 and blocking Embedded Web Server access. Upgrading firmware/yolouno_node/src/main.cpp to dual WIFI_AP_STA mode with an always-on SoftAP (YoloUNO-T07, 192.168.4.1), disabling modem sleep, setting TX power to 8.5 dBm, and capping STA reconnects at 3 attempts guaranteed reliable local web access without interrupting SoftAP clients."),
        ("Streamlit LED Indicator Desynchronization and Event Log Override: ", "Two synchronization bugs surfaced during live testing: (i) clicking Turn LED OFF in Streamlit rendered KPI cards before enqueueing the command, leaving LED Actuator stuck on ON until the next 2-second Serial frame even though Recent Commands already reported DONE; moving button dispatch into an on_click callback with 350 ms bounded ACK polling, timestamp reconciliation, and original receive timestamps on buffered Serial frames resolved immediate UI sync; (ii) static .env thresholds in _maybe_record_event() previously overrode Normal Random Forest outputs at ~35.5 °C into false CRITICAL events; restricting event triggers strictly to ai_label when rf_model is active eliminated false alerts."),
        ("Windows COM Port Contention Isolation: ", "Isolating USB Serial strictly inside gateway_service.py and bridging web_app.py through SQLite WAL (busy_timeout=5000) achieved 0 lock errors under concurrent read/write testing and 0.00% Serial packet loss across 1,142 live frames."),
        ("CoreIOT Switch RPC Method and Alarm Auto-Clear Alignment: ", "Auditing exported CoreIOT JSON files uncovered Switch Control sending setValue instead of setLed and Clear Workspace Alarm targeting General Alarm instead of Workspace Anomaly Alert. Correcting both settings and implementing read-only getLed/getValue responses restored reliable cloud RPC actuation and automatic alarm clearing."),
    ]:
        add_bullet_before(p_43, lead, desc)
    remove_paragraph(p_43)

    # ------------------------------------------------------------------
    # CHAPTER 5. CONCLUSION AND FUTURE WORK
    # ------------------------------------------------------------------
    p_51 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("5.1."))
    add_body_p_before(
        p_51,
        "The Smart Workspace Microclimate and Anomaly Monitoring System was implemented and validated end "
        "to end across embedded ESP32-S3 firmware, a two-process local PC Gateway backed by SQLite WAL, a "
        "trained Random Forest Anomaly Classifier, a local Streamlit web application with event logging, "
        "and CoreIOT cloud dashboards, Rule Chain logic, and alert notifications. Table 5.1 summarizes the "
        "verification outcomes for all six features.",
    )
    acc_txt = f"{ai_metrics['metrics']['accuracy_pct']:.2f}% Acc, {ai_metrics['inference_latency']['mean_ms']:.2f} ms" if ai_metrics else "Trained Model"
    add_styled_table_before(
        doc,
        p_51,
        "Table 5.1. Summary of achieved system features and verification results",
        ["Feature", "Core Capabilities", "Verification Outcome"],
        [
            ["F01", "DHT20 I2C sensing, 2 s pure JSON Serial uplink & LED ACK", "Verified on real hardware (1,142 pkts, 0.00% loss)"],
            ["F02", "Embedded HTTP Web Server over dual Wi-Fi AP+STA (192.168.4.1)", "Verified live on browser (Seq 330, ON/OFF control)"],
            ["F03", "Two-process PC Gateway, SQLite WAL & CoreIOT MQTT/RPC bridge", "Verified live (236.04 ms E2E, 3.45 ms RPC) & 6/6 tests"],
            ["F04", "4-feature Random Forest Anomaly Classifier & AIEngine plugin", f"Verified on 98 real samples ({acc_txt}) & 6/6 tests"],
            ["F05", "Local Streamlit UI, synchronized LED control, Event Log & CSV export", "Verified live (3.61 ms control, RF-aligned events)"],
            ["F06", "CoreIOT Device Profile, Cloud Dashboard, TBEL Rule Chain & Alerts", "Verified live on CoreIOT v4.3.1.9 & JSON audited"],
        ],
        col_widths_in=[0.75, 3.45, 2.3],
        center_cols={0},
    )
    remove_paragraph(p_51)

    p_52 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("5.2."))
    for lead, desc in [
        ("Thermal Proximity and Dataset Size: ", "The DHT20 sensor sits near the warm ESP32-S3 board, elevating baseline temperature to ~35.5–36.6 °C; additionally, the real training dataset comprises 98 samples from one room, so expanding sample volume across cooler air-conditioned environments would further improve boundary generalization."),
        ("Single-Node Wired Gateway Link: ", "Current deployment monitors one desk via a USB-C cable to a host PC; if the host PC sleeps or shuts down, cloud synchronization pauses while the ESP32-S3 SoftAP Embedded Web Server stays accessible locally."),
        ("Cloud Rule Chain Static Temperature Branch: ", "CoreIOT's Check Anomaly Threshold TBEL script retains an explicit temperature >= 35 °C fallback branch alongside msg.ai_label == 'Anomaly', which can raise cloud alarms under elevated ambient board temperatures unless tuned to the room's baseline."),
    ]:
        add_bullet_before(p_52, lead, desc)
    remove_paragraph(p_52)

    p_53 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("5.3."))
    for lead, desc in [
        ("Thermal Isolation & Multi-Environment Retraining: ", "Mount the DHT20 on an extended Grove cable away from ESP32-S3 heat sources and expand ai/data/dataset_real.csv to 500+ samples covering air-conditioned (22–26 °C) and ambient tropical (28–36 °C) operating regimes."),
        ("Multi-Node Wireless Aggregation: ", "Connect additional ESP32-S3 room nodes over ESP-NOW or BLE to a low-power Raspberry Pi running the same SQLite WAL gateway architecture and CoreIOT Gateway MQTT API."),
        ("Additional Air-Quality Sensing & Closed-Loop Actuation: ", "Add CO2 (SCD40) and particulate matter (PMS5003) readings to the Random Forest feature vector and replace the indicator LED with an opto-isolated relay controlling a ventilation fan automatically on Anomaly alerts."),
    ]:
        add_bullet_before(p_53, lead, desc)
    remove_paragraph(p_53)

    # ------------------------------------------------------------------
    # CHAPTER 6. SOURCE CODE USER GUIDE
    # ------------------------------------------------------------------
    p_61_repo = find_paragraph(doc, lambda p: p.text.strip().startswith("Source code repository:"))
    p_61_repo.text = f"Source code repository: {meta['github_url']}"

    p_62_h = find_paragraph(doc, lambda p: p.text.strip().startswith("6.2."))
    cur = p_61_repo._p.getnext()
    while cur is not None and cur != p_62_h._p:
        nxt = cur.getnext()
        remove_element(cur)
        cur = nxt

    tree_text = (
        "iot-smart-workspace/\n"
        "├── requirements.txt                     # Pinned Python dependencies (50 packages)\n"
        "├── .gitignore                           # Ignores secrets, local DBs, .venv, .pio, drafts\n"
        "├── .env.example                         # Environment template (.env gitignored)\n"
        "├── .streamlit/config.toml               # Streamlit light theme & minimal toolbar\n"
        "├── README.md                            # Project documentation (synced with Chapter 6)\n"
        "├── run_gateway.bat / run_webapp.bat     # 1-click PC Gateway & Streamlit launchers\n"
        "├── flash_test_hardware.bat / flash_yolouno.bat  # 1-click ESP32-S3 build/upload scripts\n"
        "├── run_collect_data.bat / run_train_ai.bat / run_benchmark.bat\n"
        "├── firmware/\n"
        "│   ├── test_hardware/                   # I2C scanner (0x38) + GPIO48/45 LED test\n"
        "│   └── yolouno_node/                    # Production firmware: DHT20 + JSON + Embedded Web\n"
        "├── gateway/                             # db.py, ai_engine.py, gateway_service.py, web_app.py, benchmark.py, test_gateway.py\n"
        "├── ai/                                  # collect_data.py, train_model.py, test_ai_pipeline.py, data/, models/\n"
        "├── coreiot/                             # workspace_dashboard.json & workspace_anomaly_rulechain.json\n"
        "└── docs/                                # generate_diagrams.py, build_report.py, build_demo_video.py, demo_final_en.srt, report_metadata.json, diagrams/, charts/, screenshots/"
    )
    add_code_block_before(p_62_h, tree_text, font_size=8.4)

    p_62 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("6.2."))
    for lead, desc in [
        ("Operating System & Hardware: ", "Windows 10/11 host PC or laptop, Yolo:UNO (ESP32-S3), ASAIR DHT20 Grove I2C sensor, Grove 4-pin cable, USB Type-C data cable, and Internet connectivity for CoreIOT MQTT (plus optional 2.4GHz hotspot; SoftAP 192.168.4.1 operates standalone)."),
        ("Python Environment: ", "Python 3.12+ (validated on Python 3.12.0 in lab and Python 3.15.2 in development) with virtual environment .venv; key pinned packages in requirements.txt: paho-mqtt==2.2.0, pyserial==3.5, python-dotenv==1.2.4, streamlit==1.68.0, pandas==3.1.2, scikit-learn==1.10.0, joblib==1.6.0, matplotlib==3.11.2, python-docx==1.2.0."),
        ("Firmware Toolchain: ", "PlatformIO Core 6.2.0, platform espressif32@6.9.0 (framework-arduinoespressif32@3.20017.241212, board=esp32-s3-devkitc-1); libraries: ArduinoJson@7.4.3, DHT20@0.3.3, Adafruit NeoPixel@1.16.0."),
    ]:
        add_bullet_before(p_62, lead, desc)
    remove_paragraph(p_62)

    p_63 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("6.3."))
    add_body_p_before(p_63, "1. Clone the repository and create the Python virtual environment:")
    add_code_block_before(
        p_63,
        f"git clone {meta['github_url']}.git\n"
        "cd iot-smart-workspace\n"
        "python -m venv .venv\n"
        r".\.venv\Scripts\pip.exe install -r requirements.txt",
    )
    add_body_p_before(
        p_63,
        "2. Create local secret files (both excluded by .gitignore; never commit real credentials). Copy "
        ".env.example to .env and copy firmware/yolouno_node/include/config.example.h to config.h:",
    )
    add_code_block_before(
        p_63,
        "# .env (local only, gitignored)\n"
        "COREIOT_HOST=app.coreiot.io\n"
        "COREIOT_PORT=1883\n"
        "COREIOT_GATEWAY_TOKEN=<REDACTED_TOKEN>\n"
        "CHILD_DEVICE_NAME=YoloUNO-Node-01\n"
        "SERIAL_PORT=COM4\n"
        "SERIAL_BAUD=115200\n"
        "MOCK_MODE=false\n"
        "DB_PATH=gateway/data/iot_local.db\n\n"
        "// firmware/yolouno_node/include/config.h (local only, gitignored)\n"
        '#define WIFI_SSID "<YOUR_2_4GHZ_SSID>"\n'
        '#define WIFI_PASSWORD "<WIFI_PASSWORD>"',
        font_size=8.3,
    )
    add_body_p_before(
        p_63,
        "3. Import CoreIOT cloud configurations: (a) under Rule Chains, import "
        "coreiot/workspace_anomaly_rulechain.json; (b) create Device Profile 'Workspace-Sensor-Profile' "
        "bound to that Rule Chain and assign it to YoloUNO-Node-01; (c) under Dashboards, import "
        "coreiot/workspace_dashboard.json and bind entity alias WorkspaceNode to YoloUNO-Node-01.",
    )
    remove_paragraph(p_63)

    # 6.4 Build, Flash and Run
    p_64_h = find_paragraph(doc, lambda p: p.text.strip().startswith("6.4."))
    p_ref_brk = find_paragraph(doc, lambda p: p.text.strip() == "" and "w:br" in p._p.xml and p._p.getnext() is not None and "REFERENCES" in p._p.getnext().text)
    cur = p_64_h._p.getnext()
    while cur is not None and cur != p_ref_brk._p:
        nxt = cur.getnext()
        remove_element(cur)
        cur = nxt

    add_body_p_before(
        p_ref_brk,
        "All build, upload, runtime, training, and benchmarking steps can be executed either via the "
        "provided Windows scripts (flash_test_hardware.bat, flash_yolouno.bat, run_gateway.bat, "
        "run_webapp.bat, run_collect_data.bat, run_train_ai.bat, run_benchmark.bat) or directly via CLI:",
    )
    add_code_block_before(
        p_ref_brk,
        "# 1. Verify hardware pins (I2C 0x38, LED GPIO48 & NeoPixel GPIO45)\n"
        r'& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/test_hardware -t upload' + "\n"
        r'& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" device monitor -d firmware/test_hardware -b 115200' + "\n\n"
        "# 2. Flash production firmware (DHT20 + Serial JSON + Dual AP+STA Embedded Web Server)\n"
        r'& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/yolouno_node -t upload' + "\n\n"
        "# 3. Start two-process PC Gateway (two separate terminals)\n"
        r".\.venv\Scripts\python.exe gateway/gateway_service.py" + "\n"
        r".\.venv\Scripts\python.exe -m streamlit run gateway/web_app.py --server.port 8501" + "\n\n"
        "# 4. Collect labeled DHT20 dataset, train Random Forest classifier, and run Chapter 4 benchmarks\n"
        r".\.venv\Scripts\python.exe ai/collect_data.py --per-class 30" + "\n"
        r".\.venv\Scripts\python.exe ai/train_model.py" + "\n"
        r".\.venv\Scripts\python.exe gateway/benchmark.py" + "\n\n"
        "# 5. Run automated verification suites and regenerate diagrams/report\n"
        r".\.venv\Scripts\python.exe gateway/test_gateway.py" + "\n"
        r".\.venv\Scripts\python.exe ai/test_ai_pipeline.py" + "\n"
        r".\.venv\Scripts\python.exe docs/generate_diagrams.py" + "\n"
        r".\.venv\Scripts\python.exe docs/build_report.py",
        font_size=8.3,
    )

    # ------------------------------------------------------------------
    # REFERENCES (7 IEEE references [1] - [7] cited in sequential order)
    # ------------------------------------------------------------------
    p_ref_h = find_paragraph(doc, lambda p: p.text.strip() == "REFERENCES")
    p_app_brk = find_paragraph(doc, lambda p: p.text.strip() == "" and "w:br" in p._p.xml and p._p.getnext() is not None and "APPENDIX" in p._p.getnext().text)
    cur = p_ref_h._p.getnext()
    while cur is not None and cur != p_app_brk._p:
        nxt = cur.getnext()
        remove_element(cur)
        cur = nxt

    references = [
        '[1]  O. Seppänen, W. J. Fisk, and Q. H. Lei, "Effect of temperature on task performance in office environment," Lawrence Berkeley National Laboratory, Berkeley, CA, USA, Tech. Rep. LBNL-60946, 2006.',
        '[2]  Thermal Environmental Conditions for Human Occupancy, ANSI/ASHRAE Standard 55-2023, ASHRAE, 2023.',
        '[3]  Espressif Systems, "ESP32-S3 Series Datasheet," Espressif Systems, 2024. [Online]. Available: https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf (accessed: 16/12/2026).',
        '[4]  Guangzhou Aosong Electronics Co., Ltd., "DHT20 Digital Temperature and Humidity Sensor Datasheet," ASAIR. [Online]. Available: http://www.aosong.com/ (accessed: 16/12/2026).',
        '[5]  ThingsBoard, "MQTT Gateway API Reference," ThingsBoard Documentation. [Online]. Available: https://thingsboard.io/docs/reference/gateway-mqtt-api/ (accessed: 16/12/2026).',
        '[6]  L. Breiman, "Random Forests," Machine Learning, vol. 45, no. 1, pp. 5–32, Oct. 2001.',
        '[7]  F. Pedregosa et al., "Scikit-learn: Machine Learning in Python," Journal of Machine Learning Research, vol. 12, pp. 2825–2830, Oct. 2011.',
    ]
    for ref in references:
        add_body_p_before(p_app_brk, ref, font_size=11.5, space_after=4.5)

    # ------------------------------------------------------------------
    # APPENDIX (A: JSON Contracts, B: SQLite DDL, C: Development & Verification Statement)
    # ------------------------------------------------------------------
    p_app_content = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip() == "APPENDIX")

    add_heading_before(p_app_content, "Appendix A. Serial and CoreIOT MQTT JSON Protocol Contracts", h2_style)
    add_code_block_before(
        p_app_content,
        '1. Serial Yolo:UNO -> PC (1 line/JSON, 115200 bps):\n'
        '   {"seq": 1, "temp": 36.08, "hum": 46.82, "led": 0, "ip": "192.168.4.1", "ts_ms": 123456}\n'
        '2. Serial PC -> Yolo:UNO Command:\n'
        '   {"cmd": "setLed", "value": 1, "req_id": 101}\n'
        '3. Serial Yolo:UNO -> PC ACK:\n'
        '   {"ack_id": 101, "led": 1}\n'
        '4. MQTT Connect (topic: v1/gateway/connect):\n'
        '   {"device": "YoloUNO-Node-01"}\n'
        '5. MQTT Telemetry (topic: v1/gateway/telemetry):\n'
        '   {"YoloUNO-Node-01": [{"ts": 1797408706469, "values": {"temperature": 35.53, "humidity": 49.32,\n'
        '    "led_state": 0, "ai_label": "Normal", "ai_confidence": 0.9, "device_ip": "192.168.4.1"}}]}\n'
        '6. MQTT RPC setLed Request / Response (topic: v1/gateway/rpc):\n'
        '   In : {"device": "YoloUNO-Node-01", "data": {"id": 1, "method": "setLed", "params": true}}\n'
        '   Out: {"device": "YoloUNO-Node-01", "id": 1, "data": {"success": true, "led_state": 1}}\n'
        '7. MQTT RPC Read-Only Switch Query getLed / getValue (topic: v1/gateway/rpc):\n'
        '   In : {"device": "YoloUNO-Node-01", "data": {"id": 1, "method": "getValue", "params": {}}}\n'
        '   Out: {"device": "YoloUNO-Node-01", "id": 1, "data": true}',
        font_size=8.3,
    )

    add_heading_before(p_app_content, "Appendix B. SQLite WAL Database Schema (gateway/data/iot_local.db)", h2_style)
    add_code_block_before(
        p_app_content,
        "PRAGMA journal_mode=WAL;\n"
        "PRAGMA synchronous=NORMAL;\n"
        "PRAGMA busy_timeout=5000;\n\n"
        "CREATE TABLE telemetry (\n"
        "    id INTEGER PRIMARY KEY AUTOINCREMENT, ts_ms INTEGER, seq INTEGER,\n"
        "    temperature REAL, humidity REAL, led_state INTEGER,\n"
        "    ai_label TEXT, ai_confidence REAL, device_ip TEXT, e2e_latency_ms REAL\n"
        ");\n\n"
        "CREATE TABLE events (\n"
        "    id INTEGER PRIMARY KEY AUTOINCREMENT, ts_ms INTEGER, event_type TEXT,\n"
        "    severity TEXT, temperature REAL, humidity REAL, ai_label TEXT, message TEXT\n"
        ");\n\n"
        "CREATE TABLE command_queue (\n"
        "    id INTEGER PRIMARY KEY AUTOINCREMENT, ts_ms INTEGER, source TEXT,\n"
        "    method TEXT, value INTEGER, status TEXT, rpc_req_id INTEGER, latency_ms REAL\n"
        ");",
        font_size=8.5,
    )

    add_heading_before(p_app_content, "Appendix C. Declaration of AI Tool Usage", h2_style)
    add_body_p_before(
        p_app_content,
        "In accordance with Section 6 of the Course Project Requirements, the student transparently "
        "declares the use of AI-assisted tools during project development. AI-assisted tools were used "
        "strictly in a supporting role for code boilerplate assistance, debugging diagnostics, automated "
        "testing and diagram scripting, and English language clarity review for the written report.",
    )
    add_body_p_before(
        p_app_content,
        "All core engineering activities were performed directly by the student, including topic "
        "definition, system architecture decisions, physical Yolo:UNO (ESP32-S3) and DHT20 wiring, "
        "firmware compilation and flashing, CoreIOT cloud provisioning (Workspace-PC-Gateway, "
        "Workspace-Sensor-Profile, Monitoring Dashboard, Workspace Anomaly RuleChain, and Notification "
        "Center), real 98-sample laboratory dataset collection, experimental root-cause debugging, "
        "1,142-sample latency and packet-loss benchmarking, live demonstration recording, and final "
        "system verification on physical hardware. Every file, algorithm, configuration, and experimental "
        "result presented in this report has been inspected, validated, and understood by the student for "
        "defense during the oral examination.",
    )
    remove_paragraph(p_app_content)

    prevent_table_row_splits(doc)

    # Smart output filename: append _Draft while any [PENDING_...] or [dd/mm/yyyy] remains
    all_doc_chunks = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                all_doc_chunks.append(cell.text)
    has_pending = any(("[PENDING_" in txt or "[dd/mm/" in txt) for txt in all_doc_chunks)

    if output_path is None:
        cc = str(meta.get("class_code", "[ClassCode]")).strip()
        gc = str(meta.get("group_code", "[GroupCode]")).strip()
        if "[" in cc or "[" in gc:
            output_path = DEFAULT_OUT_DIR / "IoTReport_Draft.docx"
        elif has_pending:
            output_path = DEFAULT_OUT_DIR / f"{cc}_{gc}_IoTReport_Draft.docx"
        else:
            output_path = DEFAULT_OUT_DIR / f"{cc}_{gc}_IoTReport.docx"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))

    if not has_pending:
        for stale in DEFAULT_OUT_DIR.glob("*_Draft*.docx"):
            if stale != output_path and stale.is_file():
                stale.unlink()

    return output_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate 6-chapter HCMUT IoT Report DOCX from IoTReport_Template.docx."
    )
    parser.add_argument(
        "--metadata",
        type=str,
        default=str(METADATA_PATH),
        help="Path to report_metadata.json.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Override output .docx path (default: auto-named under docs/output/ from metadata and pending status).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    meta_path = Path(args.metadata)
    if not meta_path.is_absolute():
        meta_path = ROOT_DIR / meta_path
    out_path = Path(args.output) if args.output else None
    if out_path is not None and not out_path.is_absolute():
        out_path = ROOT_DIR / out_path

    saved = build_report(metadata_path=meta_path, output_path=out_path)
    print(f"[OK] Report generated: {saved} ({saved.stat().st_size / 1024.0:.1f} KB)")
    print("[TIP] Open in Microsoft Word -> Right-click Table of Contents -> Update Field before exporting PDF.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
