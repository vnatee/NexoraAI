from datetime import datetime, timezone
from io import BytesIO

import pytest
from openpyxl import load_workbook

import app
from core.evidence_matrix_export import (
    EVIDENCE_MATRIX_COLUMNS,
    EvidenceMatrixExportError,
    build_evidence_matrix_workbook,
    normalize_evidence_matrix_rows,
    parse_evidence_matrix_markdown,
)


def _row(**overrides):
    row = {column: "value" for column in EVIDENCE_MATRIX_COLUMNS}
    row.update(overrides)
    return row


def test_evidence_matrix_export_builds_filtered_workbook_and_neutralizes_formulas():
    rows = normalize_evidence_matrix_rows(
        {"rows": [_row(Requirement="=HYPERLINK(\"bad\")", Status="Supported")]}
    )

    workbook = load_workbook(build_evidence_matrix_workbook(rows))
    worksheet = workbook["Evidence Matrix"]

    assert worksheet.freeze_panes == "A2"
    assert worksheet.auto_filter.ref == "A1:H2"
    assert [cell.value for cell in worksheet[1]] == list(EVIDENCE_MATRIX_COLUMNS)
    assert worksheet["A2"].value == "'=HYPERLINK(\"bad\")"
    assert worksheet["B2"].value == "Supported"


def test_evidence_matrix_export_rejects_missing_or_extra_columns():
    try:
        normalize_evidence_matrix_rows({"rows": [{"Requirement": "R1"}]})
    except EvidenceMatrixExportError as error:
        assert "columns" in str(error)
    else:
        raise AssertionError("invalid Evidence Matrix columns were accepted")


def test_server_parser_returns_structured_rows_and_preserves_requirement_text():
    markdown = """
| Requirement | Status | Explanation | Evidence | Source file | Page | Confidence | Gap |
| --- | --- | --- | --- | --- | --- | --- | --- |
| - Keep 99.9% uptime | Supported | Met | SLA says 99.9% | sla.pdf [source#page=2] | 2 | High | — |
"""

    rows = parse_evidence_matrix_markdown(markdown)

    assert rows[0]["Requirement"] == "- Keep 99.9% uptime"
    assert rows[0]["Status"] == "Supported"


def test_server_parser_rejects_unsupported_status():
    markdown = """
| Requirement | Status | Explanation | Evidence | Source file | Page | Confidence | Gap |
| --- | --- | --- | --- | --- | --- | --- | --- |
| REQ-1 | Maybe | Unknown | — | — | — | Low | Verify |
"""

    with pytest.raises(EvidenceMatrixExportError, match="unsupported status"):
        parse_evidence_matrix_markdown(markdown)


@pytest.mark.asyncio
async def test_evidence_matrix_export_route_returns_real_xlsx(client):
    response = await client.post(
        "/evidence-matrix/export.xlsx",
        json={"rows": [_row(Requirement="REQ-1", Status="Supported")]},
    )

    assert response.status_code == 200
    assert response.content_type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    workbook = load_workbook(BytesIO(await response.get_data()))
    assert workbook["Evidence Matrix"]["A2"].value == "REQ-1"


@pytest.mark.asyncio
async def test_evidence_matrix_job_route_is_owner_scoped_and_scheduled(client, monkeypatch):
    captured = {}
    now = datetime.now(timezone.utc)

    def fake_create(**kwargs):
        captured.update(kwargs)
        return {
            "_id": "job-1",
            "mode": kwargs["mode"],
            "conversation_id": kwargs["conversation_id"],
            "status": "queued",
            "stage": "queued",
            "progress_percent": 0,
            "attempt": 0,
            "created_at": now,
            "updated_at": now,
            "completed_at": None,
            "expires_at": now,
        }

    scheduled = []
    monkeypatch.setattr(app, "create_evidence_matrix_job", fake_create)
    monkeypatch.setattr(app, "_schedule_evidence_matrix_job", scheduled.append)
    monkeypatch.setattr(app, "_evidence_matrix_job_owner", lambda _claims: "OID_X")
    response = await client.post(
        "/evidence-matrix/jobs",
        json={
            "mode": "chat",
            "request": {
                "messages": [{"role": "user", "content": "Evaluate the checklist"}],
                "conversation_id": "e5b540f2-f6a6-45fb-baa4-45f16a68580a",
                "document_attachment_ids": ["0acf33cf-7db1-4194-9dc6-f0600ff15161"],
                "evidence_matrix": True,
            },
        },
    )

    assert response.status_code == 202
    assert captured["owner_id"] == "OID_X"
    assert isinstance(captured["auth_claims"], dict)
    assert scheduled == ["job-1"]
