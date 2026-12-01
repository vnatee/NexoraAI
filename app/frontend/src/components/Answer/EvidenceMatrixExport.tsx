import { useMemo, useState } from "react";
import { Alert, Button, Chip, Stack } from "@mui/material";
import DownloadIcon from "@mui/icons-material/Download";
import { useMsal } from "@azure/msal-react";

import { exportEvidenceMatrixXlsxApi } from "../../api";
import { getToken, useLogin } from "../../authConfig";

export const EVIDENCE_MATRIX_COLUMNS = [
    "Requirement",
    "Status",
    "Explanation",
    "Evidence",
    "Source file",
    "Page",
    "Confidence",
    "Gap"
] as const;

type EvidenceColumn = (typeof EVIDENCE_MATRIX_COLUMNS)[number];
export type EvidenceMatrixRow = Record<EvidenceColumn, string>;

const VALID_STATUSES = new Set(["Supported", "Partial or conflicting", "Missing", "Insufficient evidence"]);

function splitMarkdownRow(line: string): string[] {
    const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
    const cells: string[] = [];
    let current = "";
    let escaped = false;
    for (const character of trimmed) {
        if (escaped) {
            current += character;
            escaped = false;
        } else if (character === "\\") {
            escaped = true;
        } else if (character === "|") {
            cells.push(current.trim());
            current = "";
        } else {
            current += character;
        }
    }
    if (escaped) current += "\\";
    cells.push(current.trim());
    return cells;
}

function normalizedHeader(value: string): string {
    return value.replace(/[*_`]/g, "").replace(/\s+/g, " ").trim().toLocaleLowerCase();
}

export function parseEvidenceMatrix(markdown: string): EvidenceMatrixRow[] {
    const lines = markdown.split(/\r?\n/);
    const expected = EVIDENCE_MATRIX_COLUMNS.map(normalizedHeader);
    for (let index = 0; index < lines.length - 2; index += 1) {
        const header = splitMarkdownRow(lines[index]);
        if (header.length !== expected.length || header.map(normalizedHeader).some((value, i) => value !== expected[i])) continue;
        const separator = splitMarkdownRow(lines[index + 1]);
        if (separator.length !== expected.length || separator.some(value => !/^:?-{3,}:?$/.test(value.replace(/\s/g, "")))) continue;

        const rows: EvidenceMatrixRow[] = [];
        for (let rowIndex = index + 2; rowIndex < lines.length; rowIndex += 1) {
            if (!lines[rowIndex].includes("|")) break;
            const values = splitMarkdownRow(lines[rowIndex]);
            if (values.length !== expected.length) break;
            const row = Object.fromEntries(EVIDENCE_MATRIX_COLUMNS.map((column, columnIndex) => [column, values[columnIndex]])) as EvidenceMatrixRow;
            if (!VALID_STATUSES.has(row.Status)) return [];
            rows.push(row);
        }
        return rows;
    }
    return [];
}

function csvCell(value: string): string {
    const safe = /^[=+\-@]/.test(value) ? `'${value}` : value;
    return `"${safe.replace(/"/g, '""')}"`;
}

function download(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function EvidenceMatrixExport({
    markdown,
    structuredRows,
    isStreaming
}: {
    markdown: string;
    structuredRows?: Record<string, string>[];
    isStreaming: boolean;
}) {
    const { instance } = useMsal();
    const rows = useMemo(() => {
        if (structuredRows?.length) {
            const valid = structuredRows.every(
                row => EVIDENCE_MATRIX_COLUMNS.every(column => typeof row[column] === "string") && VALID_STATUSES.has(row.Status)
            );
            if (valid) return structuredRows as EvidenceMatrixRow[];
        }
        return parseEvidenceMatrix(markdown);
    }, [markdown, structuredRows]);
    const [exporting, setExporting] = useState(false);
    const [error, setError] = useState("");

    if (isStreaming) return null;
    if (!rows.length) {
        return <Alert severity="warning" sx={{ mt: 1 }}>Evidence Matrix export is unavailable because the answer does not contain a valid eight-column matrix.</Alert>;
    }

    const exportCsv = () => {
        const content = [
            EVIDENCE_MATRIX_COLUMNS.map(csvCell).join(","),
            ...rows.map(row => EVIDENCE_MATRIX_COLUMNS.map(column => csvCell(row[column])).join(","))
        ].join("\r\n");
        download(new Blob(["\uFEFF", content], { type: "text/csv;charset=utf-8" }), `evidence-matrix-${Date.now()}.csv`);
    };

    const exportXlsx = async () => {
        setExporting(true);
        setError("");
        try {
            const token = useLogin ? await getToken(instance) : undefined;
            const blob = await exportEvidenceMatrixXlsxApi(rows, token);
            download(blob, `evidence-matrix-${Date.now()}.xlsx`);
        } catch (caught) {
            setError(caught instanceof Error ? caught.message : "Unable to export Evidence Matrix");
        } finally {
            setExporting(false);
        }
    };

    return (
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" sx={{ mt: 1.5 }}>
            <Chip size="small" color="primary" variant="outlined" label={`Evidence Matrix · ${rows.length} requirements`} />
            <Button size="small" variant="outlined" startIcon={<DownloadIcon />} onClick={exportCsv}>CSV</Button>
            <Button size="small" variant="outlined" startIcon={<DownloadIcon />} disabled={exporting} onClick={() => void exportXlsx()}>
                {exporting ? "Preparing Excel…" : "Excel"}
            </Button>
            {error && <Alert severity="error" sx={{ width: "100%" }}>{error}</Alert>}
        </Stack>
    );
}
