#!/usr/bin/env python3
"""Build the concise InsightSphere Azure VM feature-update runbook."""

from pathlib import Path

from build_manual_docx import build

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def main() -> int:
    output = DOCS / "InsightSphere-Azure-VM-Feature-Update-Runbook.docx"
    build(
        DOCS / "insightsphere-azure-vm-feature-update-runbook.md",
        output,
        "Azure VM operators and InsightSphere release administrators",
        {},
        document_type="Quick Deployment Runbook",
        last_verified="27 November 2026",
        subject="Short repeatable procedure for updating InsightSphere on an existing Azure VM",
        keywords="InsightSphere, Azure VM, feature update, Docker Compose, backup, rollback",
    )
    print(f"Created {output.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
