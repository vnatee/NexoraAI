"""Bounded, content-only Evidence Matrix workbook export."""

from __future__ import annotations

import re
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

EVIDENCE_MATRIX_COLUMNS = (
    "Requirement",
    "Status",
    "Explanation",
    "Evidence",
    "Source file",
    "Page",
    "Confidence",
    "Gap",
)
EVIDENCE_MATRIX_STATUSES = {
    "Supported",
    "Partial or conflicting",
    "Missing",
    "Insufficient evidence",
}
MAX_EVIDENCE_MATRIX_ROWS = 1_000
MAX_EVIDENCE_MATRIX_CELL_CHARACTERS = 10_000
_ILLEGAL_EXCEL_CHARACTERS = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F]")


class EvidenceMatrixExportError(ValueError):
    pass


def _split_markdown_row(line: str) -> list[str]:
    trimmed = line.strip().removeprefix("|").removesuffix("|")
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    for character in trimmed:
        if escaped:
            current.append(character)
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(character)
    if escaped:
        current.append("\\")
    cells.append("".join(current).strip())
    return cells


def _normalized_header(value: str) -> str:
    return " ".join(re.sub(r"[*_`]", "", value).split()).casefold()


def parse_evidence_matrix_markdown(markdown: object) -> list[dict[str, str]]:
    if not isinstance(markdown, str) or not markdown.strip():
        raise EvidenceMatrixExportError("Evidence Matrix answer is empty")
    lines = markdown.splitlines()
    expected = [_normalized_header(column) for column in EVIDENCE_MATRIX_COLUMNS]
    for index in range(max(0, len(lines) - 2)):
        header = _split_markdown_row(lines[index])
        if len(header) != len(expected) or [_normalized_header(value) for value in header] != expected:
            continue
        separator = _split_markdown_row(lines[index + 1])
        if len(separator) != len(expected) or any(
            not re.fullmatch(r":?-{3,}:?", value.replace(" ", "")) for value in separator
        ):
            continue
        rows: list[dict[str, str]] = []
        for line in lines[index + 2 :]:
            if "|" not in line:
                break
            values = _split_markdown_row(line)
            if len(values) != len(expected):
                break
            row = dict(zip(EVIDENCE_MATRIX_COLUMNS, values, strict=True))
            if row["Status"] not in EVIDENCE_MATRIX_STATUSES:
                raise EvidenceMatrixExportError("Evidence Matrix contains an unsupported status")
            rows.append(row)
        if not rows:
            raise EvidenceMatrixExportError("Evidence Matrix contains no requirements")
        return [
            {
                column: _safe_cell(row[column], neutralize_formula=False)
                for column in EVIDENCE_MATRIX_COLUMNS
            }
            for row in rows
        ]
    raise EvidenceMatrixExportError("Answer does not contain a valid Evidence Matrix")


def _safe_cell(value: Any, *, neutralize_formula: bool = True) -> str:
    text = _ILLEGAL_EXCEL_CHARACTERS.sub("", str(value or "")).strip()
    if len(text) > MAX_EVIDENCE_MATRIX_CELL_CHARACTERS:
        raise EvidenceMatrixExportError("Evidence Matrix cell is too long")
    if neutralize_formula and text.startswith(("=", "+", "-", "@")):
        text = f"'{text}"
    return text


def normalize_evidence_matrix_rows(payload: object) -> list[dict[str, str]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
        raise EvidenceMatrixExportError("Evidence Matrix rows are required")
    raw_rows = payload["rows"]
    if not raw_rows or len(raw_rows) > MAX_EVIDENCE_MATRIX_ROWS:
        raise EvidenceMatrixExportError(
            f"Evidence Matrix must contain between 1 and {MAX_EVIDENCE_MATRIX_ROWS} rows"
        )
    rows: list[dict[str, str]] = []
    for raw_row in raw_rows:
        if not isinstance(raw_row, dict) or set(raw_row) != set(EVIDENCE_MATRIX_COLUMNS):
            raise EvidenceMatrixExportError("Evidence Matrix columns are invalid")
        rows.append({column: _safe_cell(raw_row[column]) for column in EVIDENCE_MATRIX_COLUMNS})
    return rows


def build_evidence_matrix_workbook(rows: list[dict[str, str]]) -> BytesIO:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Evidence Matrix"
    worksheet.freeze_panes = "A2"
    worksheet.append(EVIDENCE_MATRIX_COLUMNS)
    for cell in worksheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        worksheet.append([row[column] for column in EVIDENCE_MATRIX_COLUMNS])
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(EVIDENCE_MATRIX_COLUMNS))}{len(rows) + 1}"
    for index, column in enumerate(EVIDENCE_MATRIX_COLUMNS, start=1):
        longest = max(len(column), *(len(row[column]) for row in rows))
        worksheet.column_dimensions[get_column_letter(index)].width = min(max(longest + 2, 12), 60)
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
