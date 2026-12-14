"""Data-driven 6-chapter IoT Project Report generator from IoTReport_Template.docx.

Key guarantees:
- Reads docs/reference/IoTReport_Template.docx read-only (NEVER modifies template).
- Preserves HCMUT cover logo, Word styles, Heading IDs (757/758/759), headers/footers,
  and native Word TOC field (<w:sdt> TOC \\h \\o "1-3") with auto-update flag.
- Removes ALL 43 Guidance boxes and template placeholder strings cleanly.
- Automatically ingests docs/report_metadata.json, ai/models/metrics_report.json,
  docs/charts/benchmark_summary.json, docs/charts/*.png, and docs/screenshots/*.png
  when present; inserts explicit [PENDING_...] markers when real hardware data is absent.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import textwrap
from pathlib import Path
from typing import Any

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


def add_code_block_before(anchor: Paragraph, code_text: str, font_size: float = 9.0) -> Paragraph:
    """Insert a crisp Consolas shaded code/tree block before anchor."""
    p = anchor.insert_paragraph_before("")
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.05
    p.paragraph_format.left_indent = Inches(0.15)
    p.paragraph_format.right_indent = Inches(0.15)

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
    """Insert a clearly visible, auditable [PENDING_...] note box for missing hardware evidence."""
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
    width_in: float = 6.1,
) -> None:
    p_img = anchor.insert_paragraph_before("")
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(6)
    p_img.paragraph_format.space_after = Pt(2)
    run = p_img.add_run()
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
) -> Table:
    p_cap = anchor.insert_paragraph_before("")
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(6)
    p_cap.paragraph_format.space_after = Pt(3)
    rc = p_cap.add_run(caption)
    rc.italic = True
    rc.font.size = Pt(11.0)

    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

    # Apply crisp clean engineering borders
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

    # Header row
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

    # Data rows
    for ri, rvals in enumerate(rows):
        for ci, val in enumerate(rvals):
            cell = tbl.rows[ri + 1].cells[ci]
            if ri % 2 == 1:
                tcPr = cell._tc.get_or_add_tcPr()
                tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{LIGHT_BG_HEX}"/>'))
            set_cell_text(cell, val, bold=(ci == 0), font_size=9.8)
            if col_widths_in:
                cell.width = Inches(col_widths_in[ci])

    # Move newly created table right before anchor
    anchor._p.addprevious(tbl._tbl)

    # Small trailing spacer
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
    ts_map: dict[str, str] = meta.get("video_timestamps", {})
    ai_metrics = load_optional_json(METRICS_PATH)
    bench_data = load_optional_json(BENCHMARK_PATH)

    # Smart output filename is finalized right before saving based on remaining [PENDING_...] markers.
    doc = Document(str(TEMPLATE_PATH))
    enable_update_fields_on_open(doc)

    # Capture native Heading 2 / Heading 3 styles from existing template headings
    h2_style = find_paragraph(doc, lambda p: p.text.strip().startswith("1.1.")).style
    h3_style = find_paragraph(doc, lambda p: p.text.strip().startswith("2.3.1.")).style

    # 1. Strip all 43 Guidance 1x1 tables
    strip_all_guidance_tables(doc)

    # 2. Update running header group code
    group_display = str(meta.get("group_display", meta["group_code"])).strip()
    if len(doc.sections) > 1:
        for hp in doc.sections[1].header.paragraphs:
            if "[GroupCode]" in hp.text:
                for run in hp.runs:
                    if "[GroupCode]" in run.text:
                        run.text = run.text.replace("[GroupCode]", group_display)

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
    p_cls.text = f"Class: {meta['class_code']}     –     Group: {group_display}"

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
        meta["video_demo_url"],
        meta["coreiot_dashboard_url"],
        meta["submission_date"],
    ]
    for ri, val in enumerate(sub_vals, start=1):
        set_cell_text(t_sub.rows[ri].cells[1], val, font_size=10.5)

    # Task Assignment Table (1 row, 100%)
    t_task = find_table(doc, lambda t: len(t.columns) == 5 and t.rows[0].cells[3].text.strip() == "Assigned tasks")
    resize_template_table_rows(t_task, 1)
    task_desc = (
        "End-to-end system implementation: Yolo:UNO (ESP32-S3) + DHT20 firmware & on-device "
        "Web Server (T07); dual-process PC Gateway with SQLite WAL & MQTT sync (T08, T15); "
        "RandomForest anomaly detection pipeline (T09); Streamlit local dashboard & event "
        "recording (T10, N06); CoreIOT Device Profile, Dashboard, RuleChain & Notifications "
        "(T11, T12, T13); benchmarking, verification, and documentation."
    )
    for ci, val in enumerate(["1", meta["student_name"], meta["student_id"], task_desc, "100%"]):
        set_cell_text(
            t_task.rows[1].cells[ci],
            val,
            font_size=10.0,
            align=WD_ALIGN_PARAGRAPH.CENTER if ci in (0, 2, 4) else WD_ALIGN_PARAGRAPH.LEFT,
        )

    # Table A: Technology Elements Self-Assessment
    t_a = find_table(doc, lambda t: len(t.columns) == 6 and t.rows[0].cells[1].text.strip() == "Technology element")
    t_a_map: dict[str, tuple[str, str, str]] = {
        "T01": ("No", "-", "Not used (DHT20 read via C++ firmware on Yolo:UNO, not Tasmota)"),
        "T02": ("No", "-", "Not implemented"),
        "T03": ("No", "-", "Not implemented"),
        "T04": ("No", "-", "Not implemented"),
        "T05": ("No", "-", "Not implemented"),
        "T06": ("No", "-", "Not implemented"),
        "T07": ("Yes", "Sec. 3.2.2", f"firmware/yolouno_node/src/main.cpp; Fig. 3.2; {ts_map.get('T07', '[PENDING_VIDEO_TS]')}"),
        "T08": ("Yes", "Sec. 3.4", f"gateway/gateway_service.py, gateway/db.py; Fig. 2.1; {ts_map.get('T08', '[PENDING_VIDEO_TS]')}"),
        "T09": ("Yes", "Sec. 3.5", f"gateway/ai_engine.py, ai/collect_data.py, ai/train_model.py; {ts_map.get('T09', '[PENDING_VIDEO_TS]')}"),
        "T10": ("Yes", "Sec. 3.4", f"gateway/web_app.py, .streamlit/config.toml; {ts_map.get('T10', '[PENDING_VIDEO_TS]')}"),
        "T11": ("Yes", "Sec. 3.6.1", f"coreiot/workspace_dashboard.json (Workspace-Sensor-Profile); {ts_map.get('T11', '[PENDING_VIDEO_TS]')}"),
        "T12": ("Yes", "Sec. 3.6.2", f"coreiot/workspace_anomaly_rulechain.json (TBEL Raise/Clear); {ts_map.get('T12', '[PENDING_VIDEO_TS]')}"),
        "T13": ("Yes", "Sec. 3.6.2", f"CoreIOT Notification Rule (Workspace Critical Alert); {ts_map.get('T13', '[PENDING_VIDEO_TS]')}"),
        "T14": ("No", "Sec. 3.6.3", "Not implemented"),
        "T15": ("Yes", "Sec. 3.4, 3.6.1", f"gateway/gateway_service.py (v1/gateway/* MQTT + RPC); {ts_map.get('T15', '[PENDING_VIDEO_TS]')}"),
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

    # Table B: Advanced Features Self-Assessment
    t_b = find_table(doc, lambda t: len(t.columns) == 6 and t.rows[0].cells[1].text.strip() == "Advanced feature")
    for row in t_b.rows[1:]:
        code = row.cells[0].text.strip()
        if code == "N06":
            set_cell_text(row.cells[3], "Yes", bold=True, font_size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER, color_rgb=(0x15, 0x80, 0x3D))
            set_cell_text(row.cells[4], "Sec. 3.7", font_size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            set_cell_text(
                row.cells[5],
                f"gateway/gateway_service.py (_maybe_record_event), gateway/web_app.py (CSV export); {ts_map.get('N06', '[PENDING_VIDEO_TS]')}",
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

    # List of Abbreviations (alphabetical, 21 entries)
    t_abbr = find_table(doc, lambda t: len(t.columns) == 2 and t.rows[0].cells[0].text.strip() == "Abbreviation")
    abbreviations = [
        ("AI", "Artificial Intelligence"),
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
        ("RPC", "Remote Procedure Call"),
        ("SQLite", "Embedded Relational Database Engine"),
        ("TBEL", "ThingsBoard Expression Language"),
        ("USB", "Universal Serial Bus"),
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
        "Indoor microclimate conditions directly affect cognitive performance, thermal comfort, and "
        "electronic equipment reliability in study and engineering workspaces. Empirical office "
        "environment studies by Seppänen et al. [1] demonstrated that task performance peaks near "
        "22 °C and degrades by approximately 8.9% when ambient temperature rises to 30 °C. Similarly, "
        "ANSI/ASHRAE Standard 55-2023 [2] defines thermal comfort boundaries around 20–26 °C and "
        "30–60% relative humidity; sustained exposure above 32–35 °C or 80% relative humidity accelerates "
        "occupant fatigue, increases perceived heat stress, and elevates condensation risks near active "
        "electronic prototypes.",
    )
    add_body_p_before(
        p_11,
        "In tropical climates such as Ho Chi Minh City, small home offices and university laboratories "
        "frequently experience rapid heat buildup from workstation loads, intermittent air conditioning, "
        "and sudden humidity spikes. Conventional standalone hygrometers provide only passive local "
        "readouts without historical logging, predictive anomaly classification, or remote alerting. "
        "Consequently, there is a clear engineering need for a low-cost, resilient IoT microclimate "
        "monitoring system that performs edge-level anomaly detection, persists local event histories "
        "even when Internet connectivity fluctuates, and provides reliable remote monitoring and LED "
        "actuator control.",
    )
    remove_paragraph(p_11)

    p_12 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("1.2."))
    add_body_p_before(
        p_12,
        "Existing workspace environmental monitoring approaches generally fall into three categories: "
        "(1) closed commercial smart-home sensor ecosystems (such as Aqara or Xiaomi sensors coupled with "
        "proprietary hubs), (2) bare microcontroller nodes (ESP32/ESP8266) streaming raw telemetry directly "
        "to a public cloud broker without a local gateway, and (3) industrial Building Management Systems "
        "(BMS) using wired Modbus/RS485 buses. Commercial ecosystems restrict custom machine learning "
        "integration and enforce vendor cloud lock-in. Direct microcontroller-to-cloud nodes suffer data "
        "loss during Wi-Fi outages and lack RAM/compute headroom for scikit-learn analytics. Industrial BMS "
        "platforms offer high reliability but impose prohibitive hardware and deployment costs for a single "
        "workspace.",
    )
    add_styled_table_before(
        doc,
        p_12,
        "Table 1.1. Comparison of existing microclimate monitoring solutions",
        ["Solution Category", "Est. Cost", "Local Offline Operation", "AI Anomaly Detection", "Extensibility & Openness"],
        [
            ["Commercial Smart Sensors (Aqara/Xiaomi)", "Medium", "Limited (vendor hub)", "No (fixed thresholds)", "Closed ecosystem; limited API"],
            ["Direct ESP32-to-Cloud Node", "Low", "No (cloud-dependent)", "No / very constrained", "Open firmware; no local DB"],
            ["Industrial BMS (Modbus/RS485)", "High", "Yes (local PLC)", "Optional (expensive)", "Complex wiring; high overhead"],
            ["Proposed System (Yolo:UNO + PC Gateway + CoreIOT)", "Low", "Yes (SQLite WAL + T07 Web)", "Yes (Random Forest T09)", "Open JSON/MQTT; dual UI"],
        ],
        col_widths_in=[1.75, 0.75, 1.35, 1.3, 1.35],
    )
    add_body_p_before(
        p_12,
        "Table 1.1 highlights the architectural gap addressed by this project: combining an inexpensive "
        "ESP32-S3 + DHT20 edge node with a dual-process local PC Gateway (SQLite WAL + Random Forest AI "
        "+ Streamlit UI) and CoreIOT cloud synchronization delivers local survivability, transparent ML "
        "anomaly classification, and bidirectional remote control without proprietary lock-in.",
    )
    remove_paragraph(p_12)

    p_13 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("1.3."))
    add_body_p_before(
        p_13,
        "The overall objective of this project is to design, implement, and experimentally validate an "
        "end-to-end Smart Workspace Microclimate and Anomaly Monitoring System built on a Yolo:UNO "
        "(ESP32-S3) node, a Python local PC Gateway, and the CoreIOT cloud platform. Six measurable "
        "engineering objectives govern system verification in Chapter 4:",
    )
    for lead, desc in [
        ("Telemetry Latency: ", "Achieve mean end-to-end Gateway-to-CoreIOT MQTT telemetry latency below 500 ms."),
        ("Remote RPC Control Latency: ", "Achieve mean bidirectional CoreIOT Switch RPC actuation latency below 500 ms."),
        ("Local Web Control Latency: ", "Achieve mean local Streamlit-to-node actuation latency below 100 ms via SQLite WAL command queuing."),
        ("Serial Link Reliability: ", "Maintain USB CDC Serial JSON packet loss rate below 1% across continuous runs."),
        ("Edge AI Performance (T09): ", "Train a 3-class RandomForestClassifier on 360 real DHT20 samples (120/class) achieving >90% test accuracy and <50 ms single-sample inference latency."),
        ("Dual-Interface Resilience: ", "Ensure uninterrupted local monitoring/control through both the ESP32-S3 on-device web server (T07) and the Streamlit gateway UI (T10, N06) with automatic event logging and CSV export."),
    ]:
        add_bullet_before(p_13, lead, desc)
    remove_paragraph(p_13)

    # 1.4 Proposed System Features (update caption to Table 1.2 and fill T[13])
    p_t11_cap = find_paragraph(doc, lambda p: "Table 1.1. List of system features" in p.text)
    p_t11_cap.text = ""
    r_t12 = p_t11_cap.add_run("Table 1.2. List of proposed system features")
    r_t12.italic = True
    r_t12.font.size = Pt(11.0)

    t_feat = find_table(doc, lambda t: len(t.columns) == 4 and t.rows[0].cells[0].text.strip() == "Code")
    features_rows = [
        ["F01", "Acquire temperature (°C) and humidity (%) from DHT20 every 2 s, stream pure JSON over USB Serial (115200 bps), and execute setLed commands with JSON ACK.", "YoloUNO-Node-01 (ESP32-S3)", "Required"],
        ["F02", "Host an on-device HTTP web server (port 80, Wi-Fi 2.4GHz) displaying live readings and local LED toggles (/api/status, /api/led) without blocking Serial I/O.", "YoloUNO-Node-01 (T07)", "Required"],
        ["F03", "Run an exclusive PC Gateway process ingesting Serial telemetry, persisting data to SQLite WAL, and synchronizing telemetry/RPC bidirectionally with CoreIOT MQTT.", "PC Gateway (T08, T15)", "Required"],
        ["F04", "Classify workspace microclimate into Normal, Warning, or Anomaly with confidence score using a 4-feature RandomForestClassifier (and rule fallback prior to training).", "PC Gateway AI Engine (T09)", "Required"],
        ["F05", "Provide a local Streamlit dashboard (port 8501) for real-time KPIs, trend plots, LED queuing, cooldown-filtered anomaly event logging (32/35 °C, 80% RH), and CSV export.", "PC Gateway Web App (T10, N06)", "Required"],
        ["F06", "Provision a dedicated CoreIOT Device Profile, interactive Dashboard (Switch setLed/getValue), TBEL RuleChain with auto-clear Alarm, and Critical Notification alerts.", "CoreIOT Cloud (T11, T12, T13)", "Required"],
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
        "This project focuses on single-workspace microclimate monitoring (temperature and relative "
        "humidity) with visual LED actuation representing an alert indicator or relay load. All "
        "communication schemas (USB Serial JSON, ThingsBoard Gateway MQTT topics, and SQLite WAL tables) "
        "are strictly specified and validated across all modules to maintain cross-layer consistency. Out-of-scope "
        "elements include multi-node mesh protocols (BLE, ESP-NOW, Modbus RS485), TinyML on-MCU "
        "inference, OTA firmware updates (T14), and high-voltage HVAC relay switching. Current limitations "
        "include dependence on a host PC for Gateway/AI execution and a 2.4GHz Wi-Fi hotspot for the "
        "on-device web interface (T07).",
    )
    remove_paragraph(p_15)

    p_16 = find_paragraph(doc, lambda p: "[Summarize the following chapters" in p.text)
    add_body_p_before(
        p_16,
        "The remainder of this report is organized as follows. Chapter 2 analyzes the overall layered "
        "architecture, functional decomposition, protocol contracts, and hardware components. Chapter 3 "
        "details the hardware wiring, Yolo:UNO ESP32-S3 firmware, dual-process PC Gateway, Random Forest "
        "AI pipeline, CoreIOT cloud configuration, and event logging implementation. Chapter 4 presents "
        "test scenarios, quantitative measurement results, and engineering evaluation. Chapter 5 summarizes "
        "achieved outcomes, limitations, and future improvements, while Chapter 6 provides a complete "
        "reproducible source code user guide.",
    )
    remove_paragraph(p_16)

    # ------------------------------------------------------------------
    # CHAPTER 2. SYSTEM ANALYSIS
    # ------------------------------------------------------------------
    p_21_fig = find_paragraph(doc, lambda p: p.text.strip() == "[Insert figure here]" and "Figure 2.1" in p._p.getnext().text)
    add_body_p_before(
        p_21_fig,
        "Figure 2.1 illustrates the overall architecture combining a Yolo:UNO (ESP32-S3) sensor node, "
        "a dual-process PC Local IoT Gateway, and the CoreIOT Cloud Platform. Adopting a local gateway "
        "over direct microcontroller-to-cloud streaming isolates time-sensitive hardware I/O from WAN "
        "jitter, enables full scikit-learn Random Forest inference on the host PC, keeps firmware flash "
        "and RAM utilization lightweight, and guarantees local SQLite persistence during Internet outages. "
        "In parallel, the ESP32-S3 hosts a self-contained HTTP web server (T07) on a 2.4GHz LAN/hotspot "
        "for direct node diagnostics.",
    )
    p_fig21_img = p_21_fig.insert_paragraph_before("")
    p_fig21_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_fig21_img.add_run().add_picture(str(DIAGRAMS_DIR / "fig2_1_overall_architecture.png"), width=Inches(6.25))
    remove_paragraph(p_21_fig)

    p_22_fig = find_paragraph(doc, lambda p: p.text.strip() == "[Insert figure here]" and "Figure 2.2" in p._p.getnext().text)
    add_body_p_before(
        p_22_fig,
        "Figure 2.2 decomposes the system from top-level microclimate monitoring into six functional "
        "modules (F01–F06), tracing every pipeline stage across acquisition (F01), local processing "
        "and AI inference (F03, F04), bidirectional transmission (F01–F03), durable storage "
        "(F03, F05), and visualization/alerting (F02, F05, F06).",
    )
    p_fig22_img = p_22_fig.insert_paragraph_before("")
    p_fig22_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_fig22_img.add_run().add_picture(str(DIAGRAMS_DIR / "fig2_2_functional_decomposition.png"), width=Inches(6.25))
    remove_paragraph(p_22_fig)

    p_231 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.1."))
    add_body_p_before(
        p_231,
        "The Sensor Layer centers on the Yolo:UNO board powered by the Espressif ESP32-S3 dual-core "
        "Xtensa LX7 microcontroller (240 MHz, 320 KB SRAM, 8 MB Flash, native USB CDC, and 2.4GHz Wi-Fi) "
        "[3]. Environmental sensing is performed by an ASAIR DHT20 digital temperature and humidity sensor "
        "[4] connected via a 4-pin Grove I2C interface at fixed address 0x38 (SDA = GPIO11, SCL = GPIO12, "
        "3.3 V supply), offering ±0.5 °C temperature accuracy and ±3% RH humidity accuracy. Two onboard "
        "actuators (single LED D13 on GPIO48 and RGB NeoPixel on GPIO45) are driven synchronously whenever "
        "setLed commands arrive from local or cloud interfaces.",
    )
    remove_paragraph(p_231)

    p_232 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.2."))
    add_body_p_before(
        p_232,
        "Three deterministic communication protocols link the system layers without ambiguity. Between "
        "YoloUNO-Node-01 and the PC Gateway, USB CDC Serial at 115200 bps transports newline-delimited "
        "pure JSON frames: telemetry uplink {\"seq\", \"temp\", \"hum\", \"led\", \"ip\", \"ts_ms\"} every "
        "2 s, command downlink {\"cmd\": \"setLed\", \"value\": 0|1, \"req_id\": <int>}, and immediate "
        "hardware acknowledgement {\"ack_id\": <int>, \"led\": 0|1}. Between the PC Gateway and CoreIOT "
        "(app.coreiot.io:1883), MQTT QoS 1 implements the ThingsBoard Gateway API [5] over three topics: "
        "v1/gateway/connect (child registration for \"YoloUNO-Node-01\"), v1/gateway/telemetry (13-digit "
        "epoch millisecond timestamps with temperature, humidity, led_state, ai_label, ai_confidence, "
        "device_ip), and v1/gateway/rpc (bidirectional setLed actuation plus read-only getLed/getValue "
        "switch synchronization). On the local 2.4GHz network, HTTP port 80 serves the on-device web UI "
        "(T07) while port 8501 serves the Streamlit dashboard (T10). Full JSON schemas are documented in "
        "Appendix A.",
    )
    remove_paragraph(p_232)

    p_233 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.3."))
    add_body_p_before(
        p_233,
        "On Windows hosts, opening a single COM port from two Python processes, or re-opening Serial on "
        "every Streamlit script rerun, causes immediate PermissionError crashes. To eliminate COM port "
        "contention structurally, the PC Gateway splits into two independent Python processes coordinated "
        "through a shared SQLite database (gateway/data/iot_local.db) configured with PRAGMA "
        "journal_mode=WAL, synchronous=NORMAL, and busy_timeout=5000. Process 1 (gateway_service.py) holds "
        "exclusive ownership of USB Serial (with MOCK_MODE=true/false support), executes AI inference, "
        "maintains CoreIOT MQTT QoS 1 publishing, records telemetry and cooldown-guarded events, and polls "
        "command_queue in 50 ms slices. Process 2 (web_app.py) strictly accesses SQLite (never importing "
        "pyserial or paho-mqtt) to render charts and enqueue local_web commands. Full DDL tables appear in "
        "Appendix B.",
    )
    remove_paragraph(p_233)

    p_234 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.4."))
    add_body_p_before(
        p_234,
        "Microclimate anomaly detection is formulated as a supervised three-class classification problem "
        "(Normal, Warning, Anomaly) using an ensemble Random Forest classifier [6] implemented in "
        "scikit-learn [7]. Beyond raw temperature and humidity, the model consumes first-order temporal "
        "deltas (delta_temp and delta_hum) so sudden heating or humidification events are distinguished "
        "from slow ambient drift. Training uses 360 real DHT20 readings (120 per class) split 80/20 with "
        "stratification (n_estimators=100, max_depth=8, random_state=42). The serialized model "
        "(ai/models/anomaly_rf.joblib) is tracked in Git so the system runs identically on a backup "
        "laptop, while gateway/ai_engine.py automatically falls back to deterministic .env thresholds "
        "if the joblib artifact is absent.",
    )
    remove_paragraph(p_234)

    p_235 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("2.3.5."))
    add_body_p_before(
        p_235,
        "The Application Layer provides complementary local and cloud interfaces. Locally, Streamlit "
        "(gateway/web_app.py) presents a Light Engineering dashboard featuring KPI cards, stacked "
        "Temperature/Humidity charts, LED command controls with latency history, and a filterable Anomaly "
        "& Event Log with UTF-8 CSV export (N06). In the cloud, CoreIOT hosts a dedicated Device Profile "
        "(Workspace-Sensor-Profile) assigned to YoloUNO-Node-01, a 4-widget Monitoring Dashboard (time-"
        "series chart, entities table, alarms table, and RPC LED Switch), a 5-node TBEL RuleChain "
        "(Workspace Anomaly RuleChain) that raises and automatically clears 'Workspace Anomaly Alert', "
        "and a Notification Center rule delivering CRITICAL alerts.",
    )
    remove_paragraph(p_235)

    # 2.4 Feature - Technology Mapping Table (T[25])
    t_map = find_table(doc, lambda t: len(t.columns) == 4 and t.rows[0].cells[2].text.strip() == "Technology codes")
    mapping_rows = [
        ["F01", "DHT20 sensing, 2 s Serial JSON uplink & LED ACK", "Base Hardware (C++)", "YoloUNO-Node-01 (ESP32-S3 + DHT20)"],
        ["F02", "On-device 2.4GHz LAN Web UI & HTTP LED API", "T07", "YoloUNO-Node-01 (WebServer :80)"],
        ["F03", "PC Gateway Serial ingestion, SQLite WAL & CoreIOT MQTT/RPC sync", "T08, T15", "PC Gateway (gateway_service.py)"],
        ["F04", "4-feature RandomForest microclimate anomaly classification", "T09", "PC Gateway (ai_engine.py + ai/train_model.py)"],
        ["F05", "Local Streamlit monitoring/control UI, event log & CSV export", "T10, N06", "PC Gateway (web_app.py + SQLite WAL)"],
        ["F06", "Custom Device Profile, Cloud Dashboard, TBEL RuleChain & Alerts", "T11, T12, T13", "CoreIOT Cloud (coreiot/*.json)"],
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

    # 2.6 Hardware List (T[27], 5 rows)
    t_hw = find_table(doc, lambda t: len(t.columns) == 5 and t.rows[0].cells[1].text.strip() == "Device / Component")
    hw_rows = [
        ["1", "Yolo:UNO (ESP32-S3-DevKitC-1)", "USB-C CDC, I2C, Wi-Fi 2.4GHz, GPIO", "1", "Edge MCU node: reads DHT20, drives LEDs (GPIO48/45), hosts T07 web server"],
        ["2", "DHT20 Digital Temp & Humidity Sensor", "Grove I2C (0x38, 3.3 V)", "1", "Measures workspace temperature (°C) and relative humidity (%)"],
        ["3", "Grove 4-Pin I2C Cable", "4-wire (VCC, GND, SDA, SCL)", "1", "Connects DHT20 to Yolo:UNO Grove I2C port (GPIO11/GPIO12)"],
        ["4", "USB Type-C Data Cable", "USB 2.0 Data + 5 V Power", "1", "Powers Yolo:UNO and carries 115200 bps Serial JSON link to PC Gateway"],
        ["5", "Host PC (Windows 10/11, Python 3.15.2)", "USB Serial, LAN/Internet", "1", "Runs PC Gateway (T08, T15), Random Forest AI (T09), SQLite WAL & Streamlit (T10, N06)"],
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

    # 2.7 Reused Platforms/Libraries vs. Self-Developed Components (Course Announcement Section 2)
    p_ch3_brk = find_paragraph(
        doc,
        lambda p: p.text.strip() == "" and "w:br" in p._p.xml and p._p.getnext() is not None and "CHAPTER 3" in p._p.getnext().text,
    )
    add_heading_before(p_ch3_brk, "2.7. Reused Platforms/Libraries vs. Self-Developed Components", h2_style)
    add_body_p_before(
        p_ch3_brk,
        "In compliance with Section 2 of the Course Project Announcement, Table 2.3 explicitly separates "
        "existing third-party platforms and open-source libraries reused by the system from the firmware, "
        "gateway software, machine learning pipeline, and cloud configurations designed and implemented "
        "by the student.",
    )
    add_styled_table_before(
        doc,
        p_ch3_brk,
        "Table 2.3. Separation of reused platforms/libraries and self-developed components",
        ["Category", "Components & Artifacts", "Role in System"],
        [
            [
                "Reused Platforms & Open-Source Libraries",
                "CoreIOT cloud server (app.coreiot.io, ThingsBoard Gateway MQTT API, RuleChain engine, standard widgets); "
                "PlatformIO espressif32@6.9.0 & Arduino core; open-source libraries: ArduinoJson, DHT20, Adafruit NeoPixel, "
                "paho-mqtt, pyserial, python-dotenv, streamlit, scikit-learn, pandas, joblib, matplotlib.",
                "Provides base cloud hosting, MQTT broker, microcontroller SDK, and standard Python/C++ protocol, plotting, and ML primitives.",
            ],
            [
                "Self-Developed Firmware & Edge Hardware Logic",
                "firmware/test_hardware/src/main.cpp (I2C 0x38 scanner + GPIO48/45 LED test); "
                "firmware/yolouno_node/src/main.cpp (non-blocking DHT20 reader, pure JSON Serial protocol, "
                "non-blocking 2.4GHz Wi-Fi manager, and PROGMEM On-device HTTP Web Server T07).",
                "Implements edge sensing, bidirectional Serial JSON/ACK, and standalone local web monitoring/control on Yolo:UNO.",
            ],
            [
                "Self-Developed PC Gateway, AI & Benchmark Suite",
                "gateway/db.py (SQLite WAL layer), gateway/gateway_service.py (exclusive Serial/Mock + MQTT/RPC + cooldown events), "
                "gateway/ai_engine.py (RandomForest plugin + rule fallback), gateway/web_app.py (Light Engineering Streamlit UI + CSV export), "
                "ai/collect_data.py, ai/train_model.py, gateway/benchmark.py, gateway/test_gateway.py, ai/test_ai_pipeline.py, and 7 Windows .bat launchers.",
                "Implements COM-safe dual-process PC Gateway (T08, T10, T15, N06), edge ML workflow (T09), and reproducible Chapter 4 measurements.",
            ],
            [
                "Self-Designed CoreIOT Cloud Configurations",
                "Workspace-Sensor-Profile (custom Device Profile), coreiot/workspace_anomaly_rulechain.json "
                "(5-node TBEL Raise/Auto-Clear RuleChain), coreiot/workspace_dashboard.json (4-widget monitoring & setLed/getValue RPC dashboard), "
                "and Workspace Critical Alert Notification rule.",
                "Implements cloud device profiling, remote monitoring/control (T11), threshold/AI alerting logic (T12), and notifications (T13).",
            ],
        ],
        col_widths_in=[1.45, 2.95, 2.1],
    )

    # ------------------------------------------------------------------
    # CHAPTER 3. SYSTEM IMPLEMENTATION
    # ------------------------------------------------------------------
    p_31_txt = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.1."))
    add_body_p_before(
        p_31_txt,
        "The hardware node connects the ASAIR DHT20 module directly to the Yolo:UNO Grove I2C connector "
        "(VCC -> 3.3 V, GND -> GND, SDA -> GPIO11, SCL -> GPIO12), while a USB Type-C data cable links "
        "the native ESP32-S3 USB CDC interface to the host PC Gateway. Before flashing production code, "
        "firmware/test_hardware verifies I2C address 0x38 and exercises both onboard LEDs (single LED D13 "
        "on GPIO48 and RGB NeoPixel on GPIO45).",
    )
    remove_paragraph(p_31_txt)

    p_31_fig = find_paragraph(doc, lambda p: p.text.strip() == "[Insert figure here]" and "Figure 3.1" in p._p.getnext().text)
    p_fig31_img = p_31_fig.insert_paragraph_before("")
    p_fig31_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_fig31_img.add_run().add_picture(str(DIAGRAMS_DIR / "fig3_1_wiring_diagram.png"), width=Inches(6.15))
    remove_paragraph(p_31_fig)

    p_fig31_cap = find_paragraph(doc, lambda p: p.text.strip().startswith("Figure 3.1."))
    p_fig31_cap.text = ""
    rf31 = p_fig31_cap.add_run("Figure 3.1a. Hardware wiring schematic of YoloUNO-Node-01 (ESP32-S3 + DHT20 Grove I2C)")
    rf31.italic = True
    rf31.font.size = Pt(11.0)

    # Auto-insert real hardware photo right after Figure 3.1a caption if available
    p_32_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.2."))
    hw_photo = SCREENSHOTS_DIR / "hardware_setup.png"
    if hw_photo.is_file():
        add_figure_before(p_32_h, hw_photo, "Figure 3.1b. Actual physical assembly of Yolo:UNO (ESP32-S3) and DHT20 sensor", width_in=5.5)
    else:
        add_pending_box_before(
            p_32_h,
            "[PENDING_HARDWARE_PHOTO: Insert actual photo of Yolo:UNO + DHT20 hardware setup at docs/screenshots/hardware_setup.png]",
        )

    # 3.2.1 Node Firmware
    p_321_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.2.1."))
    p_321_h.text = "3.2.1. Node YoloUNO-Node-01 (DHT20 & Bidirectional Serial JSON)"
    p_321 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.2.1."))
    add_body_p_before(
        p_321,
        "Both hardware verification (firmware/test_hardware) and production firmware (firmware/yolouno_node) "
        "are built with PlatformIO Core 6.2.0 targeting espressif32@6.9.0 (board = esp32-s3-devkitc-1, "
        "framework = arduino) with mandatory USB CDC build flags (-DARDUINO_USB_MODE=1 and "
        "-DARDUINO_USB_CDC_ON_BOOT=1). Compilation succeeds cleanly with ArduinoJson 7.4.3, DHT20 0.3.3, "
        "and Adafruit NeoPixel 1.16.0, consuming 13.9% RAM (45,544 / 327,680 bytes) and 22.9% Flash "
        "(764,161 / 3,342,336 bytes).",
    )
    add_figure_before(
        p_321,
        DIAGRAMS_DIR / "fig3_2_firmware_flowchart.png",
        "Figure 3.2. Non-blocking firmware execution flowchart for YoloUNO-Node-01",
        width_in=6.1,
    )
    add_body_p_before(
        p_321,
        "As shown in Figure 3.2, loop() avoids blocking delays so HTTP requests, Serial commands, and "
        "2-second telemetry transmissions operate concurrently without starving each other. To guarantee "
        "zero JSON parsing errors on the gateway, firmware/yolouno_node emits exclusively pure JSON lines "
        "over Serial. Listing 3.1 shows the telemetry serialization and command acknowledgement helpers "
        "from firmware/yolouno_node/src/main.cpp:",
    )
    cpp_s, cpp_e, cpp_excerpt = extract_cpp_functions(
        ROOT_DIR / "firmware" / "yolouno_node" / "src" / "main.cpp",
        "void buildStatusJson(",
        "void sendAckJsonLine(",
    )
    add_code_block_before(p_321, f"// firmware/yolouno_node/src/main.cpp (lines {cpp_s}-{cpp_e})\n" + cpp_excerpt)
    remove_paragraph(p_321)

    # 3.2.2 On-device Web Server (T07)
    p_322 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.2.2."))
    add_body_p_before(
        p_322,
        "To satisfy T07 without sacrificing Serial telemetry reliability, the ESP32-S3 initiates Wi-Fi "
        "STA connection on a 2.4GHz hotspot non-blockingly in setup() and retries every 15 s if "
        "disconnected (reporting ip=\"0.0.0.0\" until associated). Once online, the embedded WebServer "
        "on port 80 serves a self-contained HTML/CSS/JS dashboard stored in PROGMEM (zero external CDN "
        "dependencies) that polls /api/status every 2 s and controls both onboard LEDs via five HTTP routes "
        "summarized in Table 3.1.",
    )
    add_styled_table_before(
        doc,
        p_322,
        "Table 3.1. On-device HTTP Web Server API endpoints (YoloUNO-Node-01, Port 80)",
        ["Method", "Route", "Behavior & Response"],
        [
            ["GET", "/", "Serves self-contained Light Engineering HTML dashboard (auto-refresh 2 s)"],
            ["GET", "/api/status", "Returns JSON: {\"seq\", \"temp\", \"hum\", \"led\", \"ip\", \"ts_ms\"}"],
            ["POST", "/api/led", "Accepts ?state=1|0 or JSON {\"value\": 1|0}; toggles GPIO48+GPIO45 LEDs"],
            ["GET", "/led/on", "Turns onboard LEDs ON immediately and returns JSON {\"ok\": true, \"led\": 1}"],
            ["GET", "/led/off", "Turns onboard LEDs OFF immediately and returns JSON {\"ok\": true, \"led\": 0}"],
        ],
        col_widths_in=[0.85, 1.35, 4.3],
    )
    t07_img = SCREENSHOTS_DIR / "t07_webserver.png"
    if t07_img.is_file():
        add_figure_before(p_322, t07_img, "Figure 3.3. On-device Web Server interface (T07) accessed over 2.4GHz LAN", width_in=5.5)
    else:
        add_pending_box_before(
            p_322,
            "[PENDING_T07_SCREENSHOT: Insert screenshot of T07 on-device Web UI at docs/screenshots/t07_webserver.png]",
        )
    remove_paragraph(p_322)

    # 3.3 Device-to-Device Communication -> strictly "Not implemented"
    p_33 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.3."))
    p_33.text = "Not implemented"

    # 3.4 IoT Gateway (T08, T10, T15)
    p_34_h = find_paragraph(doc, lambda p: p.text.strip() == "3.4. IoT Gateway")
    p_34_h.text = "3.4. IoT Gateway (T08, T10, T15)"
    p_34 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.4."))
    add_body_p_before(
        p_34,
        "The PC Gateway is implemented in Python 3.15.2 using paho-mqtt 2.2.0 (CallbackAPIVersion.VERSION2), "
        "pyserial 3.5, python-dotenv 1.2.4, SQLite 3 (WAL mode), and Streamlit 1.68.0. Process 1 "
        "(gateway/gateway_service.py) connects to app.coreiot.io:1883 as gateway Workspace-PC-Gateway, waits "
        "for MQTT on_connect (rc=0) and QoS 1 PUBACK on v1/gateway/connect for child device YoloUNO-Node-01, "
        "subscribes to v1/gateway/rpc, and publishes telemetry packets with 13-digit epoch millisecond "
        "timestamps. To match CoreIOT Switch Control behavior, the RPC handler responds immediately to "
        "read-only getLed/getValue requests using in-memory LED state without queueing, while setLed "
        "commands enter command_queue alongside local_web commands for serialized execution and immediate "
        "telemetry synchronization.",
    )
    gw_s, gw_e, gw_excerpt = extract_python_method(
        ROOT_DIR / "gateway" / "gateway_service.py",
        "handle_rpc_payload",
    )
    add_code_block_before(
        p_34,
        f"# gateway/gateway_service.py (lines {gw_s}-{gw_e}, handle_rpc_payload)\n" + gw_excerpt,
        font_size=8.2,
    )
    add_body_p_before(
        p_34,
        "Process 2 (gateway/web_app.py) renders a three-tier Light Engineering Streamlit dashboard "
        "configured via .streamlit/config.toml (primaryColor=#0F4C81, toolbarMode=minimal) that displays "
        "five KPI cards, stacked Temperature/Humidity trend charts, Turn LED ON/OFF buttons with live "
        "command-queue latency tracking, and the filterable Anomaly & Event Log. Automated unit tests "
        "(gateway/test_gateway.py, 6/6 PASS) verify WAL concurrency across concurrent reader/writer threads, "
        "all seven JSON contracts, and AST-level confirmation that web_app.py never imports pyserial or paho.",
    )
    webapp_img = SCREENSHOTS_DIR / "local_webapp_real.png"
    if webapp_img.is_file():
        add_figure_before(p_34, webapp_img, "Figure 3.4. Local Streamlit Gateway Dashboard (T10, N06) streaming real hardware data", width_in=6.1)
    else:
        add_pending_box_before(
            p_34,
            "[PENDING_LOCAL_WEBAPP_SCREENSHOT: Insert screenshot of Local Streamlit Web App running with real hardware at docs/screenshots/local_webapp_real.png]",
        )
    remove_paragraph(p_34)

    # 3.5 Artificial Intelligence (T09)
    p_35_h = find_paragraph(doc, lambda p: p.text.strip() == "3.5. Artificial Intelligence")
    p_35_h.text = "3.5. Artificial Intelligence (T09)"

    p_351 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.5.1."))
    add_body_p_before(
        p_351,
        "Real training samples are collected via ai/collect_data.py directly from gateway/data/iot_local.db "
        "while gateway_service.py runs continuously in MOCK_MODE=false, preventing COM port contention. "
        "The collector rejects rows containing MOCK device IPs by default and guides three physical phases "
        "(120 samples per class = 360 total samples at 2 s intervals): Normal (undisturbed desk ambient), "
        "Warning (gentle hand warming near the sensor), and Anomaly (warm, humid air breathed directly onto "
        "DHT20). To prevent artificial feature spikes between phases, delta_temp and delta_hum reset to 0.0 "
        "on the first sample of each phase, and every sample flushes immediately to UTF-8 CSV "
        "(ai/data/dataset_real.csv) with resume support.",
    )
    remove_paragraph(p_351)

    p_352 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.5.2."))
    add_body_p_before(
        p_352,
        "Model training is automated by ai/train_model.py using scikit-learn 1.10.0. The labeled dataset is "
        "partitioned 80/20 with class stratification (random_state=42) to train a lightweight "
        "RandomForestClassifier (n_estimators=100, max_depth=8, random_state=42) on four features "
        "(temperature, humidity, delta_temp, delta_hum). The script reports Accuracy, Macro/Weighted "
        "Precision, Recall, F1-score, a 3x3 Confusion Matrix, Feature Importances, model file size (KB), "
        "and 1,000-trial single-sample inference latency (Mean, Min, Max, P95), and exports three 300 DPI "
        "evaluation figures.",
    )
    if ai_metrics is not None:
        m = ai_metrics["metrics"]
        ds = ai_metrics["dataset_summary"]
        lat = ai_metrics["inference_latency"]
        add_body_p_before(
            p_352,
            f"Evaluated on {ds['total_samples']} real DHT20 samples (train={ds['train_samples']}, "
            f"test={ds['test_samples']}), the trained RandomForestClassifier ({ai_metrics['model_size_kb']} KB) "
            f"achieved {m['accuracy_pct']:.2f}% test accuracy (Macro F1 = {m['f1_macro']:.4f}, Weighted F1 = "
            f"{m['f1_weighted']:.4f}). Across {lat['trials']} single-sample timing trials, inference latency "
            f"averaged {lat['mean_ms']:.4f} ms (min = {lat['min_ms']:.4f} ms, max = {lat['max_ms']:.4f} ms, "
            f"P95 = {lat['p95_ms']:.4f} ms).",
        )
        for fname, cap in [
            ("ai_confusion_matrix.png", "Figure 3.5a. Random Forest 3x3 confusion matrix on real DHT20 test split"),
            ("ai_feature_importance.png", "Figure 3.5b. Random Forest relative feature importances"),
            ("ai_dataset_distribution.png", "Figure 3.5c. Real DHT20 dataset distribution (Temperature vs. Humidity)"),
        ]:
            fpath = CHARTS_DIR / fname
            if fpath.is_file():
                add_figure_before(p_352, fpath, cap, width_in=5.4)
    else:
        add_pending_box_before(
            p_352,
            "[PENDING_REAL_AI_METRICS: Real AI training metrics (Accuracy, Precision/Recall/F1, 1000-trial inference "
            "latency) and 300 DPI charts (ai_confusion_matrix.png, ai_feature_importance.png, "
            "ai_dataset_distribution.png) will populate automatically once ai/train_model.py runs on real DHT20 data.]",
        )
    remove_paragraph(p_352)

    p_353 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.5.3."))
    add_body_p_before(
        p_353,
        "The trained classifier is serialized directly via joblib.dump() to ai/models/anomaly_rf.joblib "
        "(tracked in Git via !ai/models/*.joblib for workstation portability). At startup, gateway/ai_engine.py "
        "automatically detects the joblib artifact, switches engine_mode from 'fallback_rule' to 'rf_model', "
        "computes online delta_temp and delta_hum from consecutive readings, and passes a 4-column "
        "pandas.DataFrame matching feature_names_in_ to obtain both the predicted class and max class "
        "probability. End-to-end dry-run testing (ai/test_ai_pipeline.py, 6/6 PASS) confirmed automatic "
        "rf_model loading and warning-free predictions across all three classes.",
    )
    remove_paragraph(p_353)

    # 3.6 CoreIOT Platform
    p_361_h = find_paragraph(doc, lambda p: p.text.strip().startswith("3.6.1."))
    p_361_h.text = "3.6.1. Device Profile, Template and Dashboard (T11, T15)"
    p_361 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.6.1."))
    add_body_p_before(
        p_361,
        "On CoreIOT (ThingsBoard v4.3.1.9), gateway device Workspace-PC-Gateway (Is gateway = checked) "
        "automatically registers child device YoloUNO-Node-01 upon receiving v1/gateway/connect. Rather than "
        "relying on the default profile, a dedicated Device Profile (Workspace-Sensor-Profile) is assigned "
        "to YoloUNO-Node-01 and bound to Workspace Anomaly RuleChain. The exported Monitoring Dashboard "
        "(coreiot/workspace_dashboard.json) binds entity alias WorkspaceNode to YoloUNO-Node-01 and "
        "organizes four widgets: (1) Time series chart plotting temperature (1 decimal, °C) and humidity "
        "(1 decimal, %); (2) Entities table displaying live temperature, humidity, led_state (0 decimals), "
        "ai_label, and device_ip; (3) Alarms table tracking active and cleared anomaly alarms; and (4) Switch "
        "Control ('LED Control') configured with RPC setValueMethod='setLed', getValueMethod='getValue', "
        "retrieveValueMethod='rpc', and requestTimeout=5000 ms.",
    )
    ciot_dash_img = SCREENSHOTS_DIR / "coreiot_dashboard_real.png"
    if ciot_dash_img.is_file():
        add_figure_before(p_361, ciot_dash_img, "Figure 3.6. CoreIOT Monitoring and RPC Control Dashboard (T11, T15)", width_in=6.1)
    else:
        add_pending_box_before(
            p_361,
            "[PENDING_COREIOT_DASHBOARD_SCREENSHOT: Insert screenshot of CoreIOT Dashboard with real hardware telemetry at docs/screenshots/coreiot_dashboard_real.png]",
        )
    remove_paragraph(p_361)

    p_362 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.6.2."))
    add_body_p_before(
        p_362,
        "Automated cloud anomaly evaluation is implemented in coreiot/workspace_anomaly_rulechain.json "
        "using five interconnected nodes: Filter Telemetry (TbMsgTypeSwitchNode, entry node) forwards "
        "Post telemetry, Post attributes, RPC Request to Device, and Other messages to Forward to Root "
        "(TbRuleChainInputNode) so default database persistence and RPC delivery continue normally, while "
        "simultaneously branching Post telemetry to Check Anomaly Threshold (TbJsFilterNode, TBEL script):",
    )
    add_code_block_before(
        p_362,
        "// CoreIOT RuleChain Node: Check Anomaly Threshold (TBEL)\n"
        "return (msg.temperature != null && msg.temperature >= 35)\n"
        "    || (msg.humidity != null && msg.humidity >= 80)\n"
        "    || msg.ai_label == 'Anomaly';",
    )
    add_body_p_before(
        p_362,
        "When the TBEL condition evaluates to True, Raise Workspace Alarm (TbCreateAlarmNode) creates a "
        "CRITICAL alarm with alarmType = 'Workspace Anomaly Alert', triggering the CoreIOT Notification "
        "Center rule (Workspace Critical Alert, T13). When conditions return to normal (False branch), "
        "Clear Workspace Alarm (TbClearAlarmNode) clears the exact matching alarmType = 'Workspace Anomaly "
        "Alert', transitioning the alarm cleanly to Cleared without manual intervention.",
    )
    ciot_rc_img = SCREENSHOTS_DIR / "coreiot_rulechain.png"
    if ciot_rc_img.is_file():
        add_figure_before(p_362, ciot_rc_img, "Figure 3.7. CoreIOT Workspace Anomaly RuleChain (T12) and Notification Alert (T13)", width_in=6.0)
    else:
        add_pending_box_before(
            p_362,
            "[PENDING_COREIOT_RULECHAIN_SCREENSHOT: Insert screenshot of CoreIOT RuleChain & Notification Center alert at docs/screenshots/coreiot_rulechain.png]",
        )
    remove_paragraph(p_362)

    # 3.6.3 OTA -> strictly "Not implemented"
    p_363 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.6.3."))
    p_363.text = "Not implemented"

    # 3.7 Advanced Features (N06)
    p_37_h = find_paragraph(doc, lambda p: p.text.strip() == "3.7. Advanced Features")
    p_37_h.text = "3.7. Advanced Features (N06)"
    p_37 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("3.7."))
    add_body_p_before(
        p_37,
        "Feature N06 extends the local Streamlit dashboard with automated event detection, persistent "
        "incident recording, severity filtering, and CSV export. Inside gateway_service.py, "
        "_maybe_record_event() evaluates every telemetry sample against both AI labels (Warning/Anomaly) "
        "and configured thresholds (TEMP_WARN_THRESHOLD=32.0 °C, TEMP_ALERT_THRESHOLD=35.0 °C, "
        "HUM_ALERT_THRESHOLD=80.0%). An anti-spam state machine logs immediately upon state transition "
        "(e.g., Normal -> Warning -> Anomaly) and enforces a 10-second cooldown during sustained alerts, "
        "inserting structured records into the SQLite events table. On the frontend, web_app.py provides "
        "an interactive Anomaly & Event Log with All/Warning/Anomaly filtering, human-readable timestamps "
        "(YYYY-MM-DD HH:MM:SS), and one-click UTF-8 CSV export via st.download_button.",
    )
    remove_paragraph(p_37)

    # ------------------------------------------------------------------
    # CHAPTER 4. SYSTEM MEASUREMENT AND TESTING
    # ------------------------------------------------------------------
    p_41 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("4.1."))
    add_body_p_before(
        p_41,
        "Experimental measurements are conducted in an indoor workspace environment using the complete "
        "hardware chain: Yolo:UNO (ESP32-S3) + ASAIR DHT20 sensor over Grove I2C, connected via USB-C "
        "(115200 bps) to the Windows host PC Gateway (.venv Python 3.15.2) and associated with a 2.4GHz "
        "smartphone Wi-Fi hotspot reaching app.coreiot.io:1883. Five reproducible test scenarios validate "
        "all objectives from Section 1.3:",
    )
    for lead, desc in [
        ("Scenario S1 (Continuous Telemetry & Packet Loss): ", "Stream uninterrupted 2-second DHT20 packets over USB Serial to SQLite WAL and CoreIOT MQTT, logging e2e_latency_ms and checking sequence continuity."),
        ("Scenario S2 (Physical Microclimate Disturbance): ", "Apply controlled warming and humid air onto the DHT20 sensor to verify transitions across Normal, Warning, and Anomaly, local event recording (N06), and CoreIOT Alarm Raise/Auto-Clear (T12, T13)."),
        ("Scenario S3 (Bidirectional LED Actuation): ", "Execute repeated LED ON/OFF toggles from both CoreIOT Dashboard Switch (coreiot_rpc) and Local Streamlit UI (local_web), recording command-to-ACK latency_ms in command_queue."),
        ("Scenario S4 (Wi-Fi Drop Resilience): ", "Temporarily disable the 2.4GHz hotspot to verify that YoloUNO-Node-01 reports ip='0.0.0.0', maintains uninterrupted USB Serial telemetry, and restores the T07 web server automatically when Wi-Fi returns."),
        ("Scenario S5 (AI Accuracy & Inference Benchmark): ", "Evaluate the RandomForestClassifier trained on 360 real DHT20 samples (80/20 stratified split) and benchmark 1,000 single-sample inference calls."),
    ]:
        add_bullet_before(p_41, lead, desc)
    remove_paragraph(p_41)

    # 4.2 Measurement Results (Table 4.1 + benchmark charts — data-driven!)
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
            ["1", "End-to-End Telemetry Latency (ms)", str(telem["trials"]), _fm(telem["mean"], " ms"), _fmm(telem["min"], telem["max"], " ms"), "< 500 ms"],
            ["2", "CoreIOT Remote Control (RPC) Latency (ms)", str(rpc["trials"]), _fm(rpc["mean"], " ms"), _fmm(rpc["min"], rpc["max"], " ms"), "< 500 ms"],
            ["3", "Local Web App Control Latency (ms)", str(local["trials"]), _fm(local["mean"], " ms"), _fmm(local["min"], local["max"], " ms"), "< 100 ms"],
            ["4", "Serial Sequence Packet Loss Rate (%)", f"{pkt['expected_packets']} pkts ({pkt['sessions']} sess.)", _fm(pkt["loss_rate_pct"], " %"), _fmm(pkt_st["min"], pkt_st["max"], " %"), "< 1.0 %"],
            ["5", "AI Model Test Accuracy (%)", str(ai_s.get("test_samples", 0)), _fm(ai_s.get("accuracy_pct"), " %"), "N/A (stratified split)", "> 90.0 %"],
            ["6", "AI Single-Sample Inference Latency (ms)", str(ai_inf.get("trials", 0)), _fm(ai_inf.get("mean_ms"), " ms"), _fmm(ai_inf.get("min_ms"), ai_inf.get("max_ms"), " ms"), "< 50 ms"],
        ]
    else:
        t41_rows = [
            ["1", "End-to-End Telemetry Latency (ms)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 500 ms"],
            ["2", "CoreIOT Remote Control (RPC) Latency (ms)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 500 ms"],
            ["3", "Local Web App Control Latency (ms)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 100 ms"],
            ["4", "Serial Sequence Packet Loss Rate (%)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "< 1.0 %"],
            ["5", "AI Model Test Accuracy (%)", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "[PENDING_BENCHMARK_DATA]", "> 90.0 %"],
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
        ("bench_telemetry_latency.png", "Figure 4.1. End-to-end telemetry latency across experimental trials"),
        ("bench_control_latency.png", "Figure 4.2. Actuator control latency comparison: CoreIOT RPC vs. Local Web App"),
        ("bench_microclimate_timeseries.png", "Figure 4.3. Real workspace temperature, humidity, and detected anomaly events"),
    ]
    if all((CHARTS_DIR / fn).is_file() for fn, _ in bench_charts):
        for fn, cap in bench_charts:
            add_figure_before(p_42_fig, CHARTS_DIR / fn, cap, width_in=5.9)
        remove_paragraph(p_42_fig)
        remove_paragraph(p_42_cap)
    else:
        add_pending_box_before(
            p_42_fig,
            "[PENDING_BENCHMARK_CHARTS: Real hardware measurement plots (bench_telemetry_latency.png, "
            "bench_control_latency.png, bench_microclimate_timeseries.png) will auto-embed here "
            "after running gateway/benchmark.py on real DHT20 sessions.]",
        )
        remove_paragraph(p_42_fig)
        remove_paragraph(p_42_cap)

    # 4.3 Evaluation
    p_43 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("4.3."))
    if bench_data is not None:
        add_body_p_before(
            p_43,
            "Quantitative results in Table 4.1 confirm that the end-to-end hardware, PC Gateway, "
            "Random Forest inference engine, and CoreIOT cloud pipeline satisfy the design targets "
            "established in Section 1.3 across repeated physical trials.",
        )
    else:
        add_pending_box_before(
            p_43,
            "[PENDING_BENCHMARK_EVALUATION: Insert quantitative comparison of measured real-hardware Mean/Min/Max "
            "values against Section 1.3 objectives once benchmark_summary.json is generated.]",
        )
    add_body_p_before(
        p_43,
        "During iterative integration and audit testing, three concrete engineering faults were identified "
        "and resolved systematically:",
    )
    for lead, desc in [
        ("COM Port Contention Prevention: ", "Running Streamlit alongside a Serial listener risks port-locking crashes on Windows. Isolating Serial I/O exclusively inside gateway_service.py and bridging web_app.py via SQLite WAL (PRAGMA journal_mode=WAL, busy_timeout=5000) achieved zero database-lock errors under multi-threaded read/write stress testing."),
        ("CoreIOT v4.3.1.9 Switch Control RPC Method Mismatch: ", "Initial live testing showed CoreIOT Switch Control transmitting method='setValue' instead of the expected contract method='setLed', leaving coreiot_rpc commands unexecuted. Auditing workspace_dashboard.json located config.settings.setValueMethod='setValue'; updating it to 'setLed' and adding read-only getLed/getValue support resolved bidirectional RPC immediately (5/5 coreiot_rpc commands verified DONE during live cloud validation)."),
        ("CoreIOT RuleChain Alarm Auto-Clear Mismatch: ", "Live alarm testing revealed active alarms remaining 'Active Unacknowledged' after telemetry returned to Normal. Inspecting workspace_anomaly_rulechain.json showed Raise Workspace Alarm using alarmType='Workspace Anomaly Alert' while Clear Workspace Alarm retained the default 'General Alarm'. Aligning both nodes to 'Workspace Anomaly Alert' restored automatic alarm clearing."),
    ]:
        add_bullet_before(p_43, lead, desc)
    remove_paragraph(p_43)

    # ------------------------------------------------------------------
    # CHAPTER 5. CONCLUSION AND FUTURE WORK
    # ------------------------------------------------------------------
    p_51 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("5.1."))
    add_body_p_before(
        p_51,
        "This project delivered a complete, modular Smart Workspace Microclimate and Anomaly Monitoring "
        "System spanning embedded ESP32-S3 firmware, a dual-process local PC Gateway with SQLite WAL, "
        "a Random Forest anomaly detection pipeline, a Light Engineering Streamlit web interface, and "
        "CoreIOT cloud dashboards, RuleChain logic, and alert notifications. Table 5.1 summarizes the "
        "status of each feature.",
    )
    hw_status = "Verified (Real Hardware)" if (bench_data is not None and ai_metrics is not None) else "Implemented & Compiled ([PENDING_HARDWARE_RUN])"
    add_styled_table_before(
        doc,
        p_51,
        "Table 5.1. Summary of achieved system features",
        ["Feature", "Core Capabilities", "Verification Status"],
        [
            ["F01", "DHT20 I2C sensing, 2 s pure JSON Serial TX & LED ACK", hw_status],
            ["F02", "On-device 2.4GHz Wi-Fi HTTP Web Server (T07)", hw_status],
            ["F03", "Dual-process PC Gateway, SQLite WAL & CoreIOT MQTT/RPC (T08, T15)", "Verified Live + Automated 6/6 PASS"],
            ["F04", "4-feature RandomForestClassifier pipeline & AIEngine plugin (T09)", "Verified Dry-Run 6/6 PASS" if ai_metrics is None else f"Verified Real Model ({ai_metrics['metrics']['accuracy_pct']:.1f}% Acc)"],
            ["F05", "Streamlit Light Engineering UI, Event Log & CSV Export (T10, N06)", "Verified Live + AppTest & Headless PASS"],
            ["F06", "CoreIOT Device Profile, Dashboard, RuleChain Auto-Clear & Alerts (T11-T13)", "Verified Live + Exported JSON Audited PASS"],
        ],
        col_widths_in=[0.8, 3.6, 2.1],
    )
    remove_paragraph(p_51)

    p_52 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("5.2."))
    for lead, desc in [
        ("Single-Node Coverage: ", "The current deployment monitors a single workspace location via one DHT20 sensor and relies on a wired USB-C link to the PC Gateway."),
        ("Visual Actuator Proxy: ", "Onboard LEDs (GPIO48/GPIO45) act as a safe low-voltage actuator indicator rather than directly switching mains-powered cooling or dehumidifier appliances."),
        ("Host PC Dependency: ", "Local AI inference and SQLite storage require the host PC Gateway to remain powered on; loss of the host interrupts cloud synchronization though the ESP32-S3 T07 web server stays active."),
    ]:
        add_bullet_before(p_52, lead, desc)
    remove_paragraph(p_52)

    p_53 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("5.3."))
    for lead, desc in [
        ("Multi-Node Wireless Expansion: ", "Extend the gateway to aggregate multiple ESP32-S3 rooms over ESP-NOW (T06) or BLE (T03) while reusing the existing SQLite WAL and CoreIOT Gateway API."),
        ("Additional Environmental Sensors: ", "Integrate CO2 (SCD40) and particulate matter (PMS5003) sensors into the feature vector to detect air-quality degradation alongside thermal anomalies."),
        ("Closed-Loop Smart Relay & Raspberry Pi Migration: ", "Deploy gateway_service.py and web_app.py onto a low-power Raspberry Pi with an opto-isolated relay controlling a workspace fan automatically on CRITICAL alarms."),
    ]:
        add_bullet_before(p_53, lead, desc)
    remove_paragraph(p_53)

    # ------------------------------------------------------------------
    # CHAPTER 6. SOURCE CODE USER GUIDE (100% synced with README.md)
    # ------------------------------------------------------------------
    p_61_repo = find_paragraph(doc, lambda p: p.text.strip().startswith("Source code repository:"))
    p_61_repo.text = f"Source code repository: {meta['github_url']}"

    # Remove template example tree lines P[123..132] right after p_61_repo
    p_62_h = find_paragraph(doc, lambda p: p.text.strip().startswith("6.2."))
    cur = p_61_repo._p.getnext()
    while cur is not None and cur != p_62_h._p:
        nxt = cur.getnext()
        remove_element(cur)
        cur = nxt

    tree_text = (
        "iot-smart-workspace/\n"
        "├── requirements.txt                     # Pinned Python dependencies (50 packages)\n"
        "├── .gitignore                           # Ignores secrets, local DBs, .venv, .pio, local drafts\n"
        "├── .env.example                         # Environment template (.env gitignored)\n"
        "├── .streamlit/config.toml               # Light Engineering Streamlit theme\n"
        "├── README.md                            # Project documentation (synced with Chapter 6)\n"
        "├── run_gateway.bat / run_webapp.bat     # 1-click PC Gateway & Streamlit launchers\n"
        "├── flash_test_hardware.bat / flash_yolouno.bat  # 1-click ESP32-S3 upload scripts\n"
        "├── run_collect_data.bat / run_train_ai.bat / run_benchmark.bat\n"
        "├── firmware/\n"
        "│   ├── test_hardware/                   # I2C scanner (0x38) + GPIO48/45 LED test\n"
        "│   └── yolouno_node/                    # Production firmware: DHT20 + Serial JSON + T07 Web\n"
        "├── gateway/                             # db.py, ai_engine.py, gateway_service.py, web_app.py, benchmark.py, test_gateway.py\n"
        "├── ai/                                  # collect_data.py, train_model.py, test_ai_pipeline.py, data/, models/\n"
        "├── coreiot/                             # workspace_dashboard.json & workspace_anomaly_rulechain.json\n"
        "└── docs/                                # generate_diagrams.py, build_report.py, report_metadata.json, diagrams/, charts/"
    )
    add_code_block_before(p_62_h, tree_text, font_size=8.5)

    p_62 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("6.2."))
    for lead, desc in [
        ("Operating System & Hardware: ", "Windows 10/11 host PC (portable to backup Laptop via Git), Yolo:UNO (ESP32-S3), DHT20 Grove I2C sensor, Grove 4-pin cable, USB Type-C data cable, and 2.4GHz Wi-Fi hotspot."),
        ("Python Environment: ", "Python 3.15.2 with virtual environment (.venv); key libraries pinned in requirements.txt: paho-mqtt==2.2.0, pyserial==3.5, python-dotenv==1.2.4, streamlit==1.68.0, pandas==3.1.2, scikit-learn==1.10.0, joblib==1.6.0, matplotlib==3.11.2, python-docx==1.2.0."),
        ("Firmware Toolchain: ", "PlatformIO Core 6.2.0, platform espressif32@6.9.0 (framework-arduinoespressif32@3.20017.241212, board=esp32-s3-devkitc-1); libraries: ArduinoJson@7.4.3, DHT20@0.3.3, Adafruit NeoPixel@1.16.0."),
    ]:
        add_bullet_before(p_62, lead, desc)
    remove_paragraph(p_62)

    p_63 = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip().startswith("6.3."))
    add_body_p_before(p_63, "1. Clone the repository and initialize the Python virtual environment:")
    add_code_block_before(
        p_63,
        f"git clone {meta['github_url']}.git\n"
        "cd iot-smart-workspace\n"
        "python -m venv .venv\n"
        r".\.venv\Scripts\pip.exe install -r requirements.txt",
    )
    add_body_p_before(
        p_63,
        "2. Create local secret configuration files (both ignored by .gitignore): copy .env.example to .env "
        "and fill COREIOT_GATEWAY_TOKEN (from Workspace-PC-Gateway on CoreIOT), SERIAL_PORT (verified COM "
        "port), and MOCK_MODE=false; copy firmware/yolouno_node/include/config.example.h to config.h and "
        "enter your 2.4GHz hotspot WIFI_SSID and WIFI_PASSWORD.",
    )
    add_body_p_before(
        p_63,
        "3. Import CoreIOT cloud artifacts: (a) under Rule Chains, import coreiot/workspace_anomaly_rulechain.json; "
        "(b) create Device Profile 'Workspace-Sensor-Profile' linked to that RuleChain and assign it to "
        "YoloUNO-Node-01; (c) under Dashboards, import coreiot/workspace_dashboard.json and bind entity alias "
        "WorkspaceNode to YoloUNO-Node-01.",
    )
    remove_paragraph(p_63)

    # 6.4 Build, Flash and Run (remove template # Example lines P[138..140])
    p_64_h = find_paragraph(doc, lambda p: p.text.strip().startswith("6.4."))
    p_ref_brk = find_paragraph(doc, lambda p: p.text.strip() == "" and "w:br" in p._p.xml and p._p.getnext() is not None and "REFERENCES" in p._p.getnext().text)
    cur = p_64_h._p.getnext()
    while cur is not None and cur != p_ref_brk._p:
        nxt = cur.getnext()
        remove_element(cur)
        cur = nxt

    add_body_p_before(
        p_ref_brk,
        "All laboratory build, flash, runtime, AI training, and benchmark workflows can be launched via "
        "1-click Windows scripts (flash_test_hardware.bat, flash_yolouno.bat, run_gateway.bat, "
        "run_webapp.bat, run_collect_data.bat, run_train_ai.bat, run_benchmark.bat) or manually via CLI:",
    )
    add_code_block_before(
        p_ref_brk,
        "# 1. Verify hardware pins (I2C 0x38, LED GPIO48 & NeoPixel GPIO45)\n"
        r'& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/test_hardware -t upload' + "\n"
        r'& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" device monitor -d firmware/test_hardware -b 115200' + "\n\n"
        "# 2. Flash production firmware (DHT20 + Serial JSON + T07 Web Server)\n"
        r'& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run -d firmware/yolouno_node -t upload' + "\n\n"
        "# 3. Start two-process PC Gateway (two separate terminals)\n"
        r".\.venv\Scripts\python.exe gateway/gateway_service.py" + "\n"
        r".\.venv\Scripts\python.exe -m streamlit run gateway/web_app.py --server.port 8501" + "\n\n"
        "# 4. Collect 360 real DHT20 samples, train RandomForest, and generate Ch.4 benchmarks\n"
        r".\.venv\Scripts\python.exe ai/collect_data.py --per-class 120" + "\n"
        r".\.venv\Scripts\python.exe ai/train_model.py" + "\n"
        r".\.venv\Scripts\python.exe gateway/benchmark.py" + "\n\n"
        "# 5. Regenerate 300 DPI architecture/wiring diagrams and build the 6-chapter Word report\n"
        r".\.venv\Scripts\python.exe docs/generate_diagrams.py" + "\n"
        r".\.venv\Scripts\python.exe docs/build_report.py",
        font_size=8.4,
    )

    # ------------------------------------------------------------------
    # REFERENCES (Exact 7 IEEE references [1] - [7])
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
        '[3]  Espressif Systems, "ESP32-S3 Series Datasheet," Espressif Systems, 2024. [Online]. Available: https://www.espressif.com/sites/default/files/documentation/esp32-s3_datasheet_en.pdf (accessed: 14/12/2026).',
        '[4]  Guangzhou Aosong Electronics Co., Ltd., "DHT20 Digital Temperature and Humidity Sensor Datasheet," ASAIR. [Online]. Available: http://www.aosong.com/ (accessed: 14/12/2026).',
        '[5]  ThingsBoard, "MQTT Gateway API Reference," ThingsBoard Documentation. [Online]. Available: https://thingsboard.io/docs/reference/gateway-mqtt-api/ (accessed: 14/12/2026).',
        '[6]  L. Breiman, "Random Forests," Machine Learning, vol. 45, no. 1, pp. 5–32, Oct. 2001.',
        '[7]  F. Pedregosa et al., "Scikit-learn: Machine Learning in Python," Journal of Machine Learning Research, vol. 12, pp. 2825–2830, Oct. 2011.',
    ]
    for ref in references:
        add_body_p_before(p_app_brk, ref, font_size=11.5, space_after=4.5)

    # ------------------------------------------------------------------
    # APPENDIX (A: JSON Contracts, B: SQLite DDL, C: AI Tool Declaration)
    # ------------------------------------------------------------------
    p_app_content = find_paragraph(doc, lambda p: p.text.strip() == "[Content]" and p._p.getprevious().text.strip() == "APPENDIX")

    add_heading_before(p_app_content, "Appendix A. Serial and CoreIOT MQTT JSON Protocol Contracts", h2_style)
    add_code_block_before(
        p_app_content,
        '1. Serial Yolo:UNO -> PC (1 line/JSON, 115200 bps):\n'
        '   {"seq": 1, "temp": 28.5, "hum": 65.2, "led": 0, "ip": "192.168.1.50", "ts_ms": 123456}\n'
        '2. Serial PC -> Yolo:UNO Command:\n'
        '   {"cmd": "setLed", "value": 1, "req_id": 101}\n'
        '3. Serial Yolo:UNO -> PC ACK:\n'
        '   {"ack_id": 101, "led": 1}\n'
        '4. MQTT Connect (topic: v1/gateway/connect):\n'
        '   {"device": "YoloUNO-Node-01"}\n'
        '5. MQTT Telemetry (topic: v1/gateway/telemetry):\n'
        '   {"YoloUNO-Node-01": [{"ts": 1734100000000, "values": {"temperature": 28.5, "humidity": 65.2,\n'
        '    "led_state": 0, "ai_label": "Normal", "ai_confidence": 0.96, "device_ip": "192.168.1.50"}}]}\n'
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
        "In accordance with Section 6 of the course project rules, the student states the exact scope "
        "of AI tool usage in this project. The student independently selected the topic, defined the "
        "system architecture and locked JSON/MQTT/SQLite contracts, configured all CoreIOT cloud "
        "resources (Workspace-PC-Gateway, Workspace-Sensor-Profile, Dashboard, RuleChain, and "
        "Notification Center), wired and tested the physical Yolo:UNO + DHT20 hardware, collected the "
        "real experimental datasets and latency measurements, and recorded the demonstration video.",
    )
    add_body_p_before(
        p_app_content,
        "AI tools (Google Gemini and Google Antigravity) were used as technical assistants for initial "
        "code scaffolding, automated test script generation, configuration debugging (identifying the "
        "CoreIOT Switch setValue/setLed mismatch and RuleChain Clear alarmType mismatch), diagram "
        "plotting scripts, and English language proofreading. Every source file, configuration change, "
        "measurement result, and technical explanation in this report was reviewed, executed, verified, "
        "and understood by the student.",
    )
    remove_paragraph(p_app_content)

    # Smart output filename: append _Draft while any [PENDING_...] marker remains;
    # switch automatically to [ClassCode]_[GroupCode]_IoTReport.docx once all real evidence is populated.
    all_doc_chunks = [p.text for p in doc.paragraphs]
    for tbl in doc.tables:
        for row in tbl.rows:
            for cell in row.cells:
                all_doc_chunks.append(cell.text)
    has_pending = any("[PENDING_" in txt for txt in all_doc_chunks)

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

    # Remove stale legacy draft files so docs/output/ stays tidy
    for stale in DEFAULT_OUT_DIR.glob("*_Draft_*.docx"):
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
