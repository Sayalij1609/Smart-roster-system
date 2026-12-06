import csv
import io
import re
from typing import Any
from xml.sax.saxutils import escape
import zipfile

_INVALID_XML_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _sanitize_text(value: Any) -> str:
    if value is None:
        return ""
    cleaned = _INVALID_XML_CHARS_RE.sub("", str(value))
    return cleaned


def _csv_safe_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    text_val = str(value)
    if text_val and text_val[0] in ("=", "+", "@"):
        return "'" + text_val
    return text_val


def export_rows_to_csv_bytes(
    headers: list[str],
    rows: list[list[Any]],
) -> bytes:
    """Render headers and rows as UTF-8-with-BOM CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([_csv_safe_cell(h) for h in headers])
    for row in rows:
        writer.writerow([_csv_safe_cell(cell) for cell in row])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_rows_to_tsv_text(
    headers: list[str],
    rows: list[list[Any]],
) -> str:
    """Render headers and rows as clean tab-separated text for Google Sheets paste."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
    writer.writerow([_csv_safe_cell(h) for h in headers])
    for row in rows:
        writer.writerow([_csv_safe_cell(cell) for cell in row])
    return buf.getvalue()


def _col_letter(idx_one_based: int) -> str:
    result: list[str] = []
    n = idx_one_based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        result.append(chr(ord("A") + rem))
    return "".join(reversed(result))


def _build_styles_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="10"/><color rgb="FF0F172A"/><name val="Calibri"/></font>'
        '<font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="4">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF1E3A8A"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF8FAFC"/></patternFill></fill>'
        '</fills>'
        '<borders count="2">'
        '<border><left/><right/><top/><bottom/><diagonal/></border>'
        '<border>'
        '<left style="thin"><color rgb="FFE2E8F0"/></left>'
        '<right style="thin"><color rgb="FFE2E8F0"/></right>'
        '<top style="thin"><color rgb="FFE2E8F0"/></top>'
        '<bottom style="thin"><color rgb="FFE2E8F0"/></bottom>'
        '<diagonal/>'
        '</border>'
        '</borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/>'
        '<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1"/>'
        '</cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>'
    )


def _build_sheet_xml(headers: list[str], rows: list[list[Any]]) -> str:
    num_cols = max(1, len(headers))
    col_widths = [max(10, len(str(h)) + 4) for h in headers]
    for row in rows[:500]:
        for idx, val in enumerate(row):
            if idx < len(col_widths):
                col_widths[idx] = min(44, max(col_widths[idx], len(_sanitize_text(val)) + 3))

    cols_xml = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(col_widths)
    )

    all_rows = [headers, *rows]
    sheet_rows_xml: list[str] = []
    for row_idx, row_vals in enumerate(all_rows, start=1):
        style_id = 1 if row_idx == 1 else (2 if row_idx % 2 == 1 else 0)
        cells_xml: list[str] = []
        for col_idx, raw_val in enumerate(row_vals, start=1):
            ref = f"{_col_letter(col_idx)}{row_idx}"
            if raw_val is None or raw_val == "":
                cells_xml.append(f'<c r="{ref}" s="{style_id}"/>')
            elif isinstance(raw_val, bool):
                txt = escape("Yes" if raw_val else "No")
                cells_xml.append(
                    f'<c r="{ref}" t="inlineStr" s="{style_id}"><is><t>{txt}</t></is></c>'
                )
            elif isinstance(raw_val, (int, float)):
                cells_xml.append(f'<c r="{ref}" t="n" s="{style_id}"><v>{raw_val}</v></c>')
            else:
                txt = escape(_sanitize_text(raw_val))
                cells_xml.append(
                    f'<c r="{ref}" t="inlineStr" s="{style_id}">'
                    f'<is><t xml:space="preserve">{txt}</t></is></c>'
                )
        ht = ' ht="22" customHeight="1"' if row_idx == 1 else ""
        sheet_rows_xml.append(f'<row r="{row_idx}"{ht}>{"".join(cells_xml)}</row>')

    last_ref = f"{_col_letter(num_cols)}{len(all_rows)}"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews>'
        '<sheetView tabSelected="1" workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView>'
        '</sheetViews>'
        '<sheetFormatPr defaultRowHeight="18"/>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        f'<autoFilter ref="A1:{last_ref}"/>'
        '</worksheet>'
    )


def export_sheets_to_xlsx_bytes(sheets: list[dict[str, Any]]) -> bytes:
    """
    Generate a valid multi-sheet .xlsx (Office Open XML) archive in memory
    with styled headers, column widths, auto-filters, and frozen header rows.

    Each element in `sheets` must have: name (str), headers (list[str]), rows (list[list[Any]]).
    """
    if not sheets:
        raise ValueError("At least one worksheet is required for XLSX export.")

    out = io.BytesIO()
    with zipfile.ZipFile(out, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        sheet_overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for i in range(1, len(sheets) + 1)
        )
        content_types_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f"{sheet_overrides}"
            "</Types>"
        )
        zf.writestr("[Content_Types].xml", content_types_xml)

        root_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            "</Relationships>"
        )
        zf.writestr("_rels/.rels", root_rels_xml)

        workbook_sheets_xml = "".join(
            f'<sheet name="{escape(_sanitize_text(sheet["name"])[:31] or f"Sheet{i}")}" '
            f'sheetId="{i}" r:id="rId{i}"/>'
            for i, sheet in enumerate(sheets, start=1)
        )
        workbook_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{workbook_sheets_xml}</sheets>"
            "</workbook>"
        )
        zf.writestr("xl/workbook.xml", workbook_xml)

        wb_rels = "".join(
            f'<Relationship Id="rId{i}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(sheets) + 1)
        )
        styles_rid = len(sheets) + 1
        wb_rels_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{wb_rels}"
            f'<Relationship Id="rId{styles_rid}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/>'
            "</Relationships>"
        )
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/styles.xml", _build_styles_xml())

        for i, sheet in enumerate(sheets, start=1):
            zf.writestr(
                f"xl/worksheets/sheet{i}.xml",
                _build_sheet_xml(sheet["headers"], sheet["rows"]),
            )

    return out.getvalue()
