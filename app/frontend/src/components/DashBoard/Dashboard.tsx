import React, { useEffect, useMemo, useRef, useState } from "react";
import {
    Alert, Box, Button as MuiButton, Chip, Dialog, DialogContent, DialogTitle,
    FormControl, InputLabel, MenuItem, Paper, Select, Skeleton, Stack, Tab,
    Tabs, TextField, Typography
} from "@mui/material";
import AnalyticsOutlinedIcon from "@mui/icons-material/AnalyticsOutlined";
import AutoAwesomeOutlinedIcon from "@mui/icons-material/AutoAwesomeOutlined";
import DescriptionOutlinedIcon from "@mui/icons-material/DescriptionOutlined";
import InputOutlinedIcon from "@mui/icons-material/InputOutlined";
import OutputOutlinedIcon from "@mui/icons-material/OutputOutlined";
import RefreshIcon from "@mui/icons-material/Refresh";
import AutorenewIcon from "@mui/icons-material/Autorenew";
import CloseIcon from "@mui/icons-material/Close";
import DownloadIcon from "@mui/icons-material/Download";
import PictureAsPdfIcon from "@mui/icons-material/PictureAsPdf";
import GraphicEqIcon from "@mui/icons-material/GraphicEq";
import GridOnIcon from "@mui/icons-material/GridOn";
import { BarChart } from "@mui/x-charts/BarChart";
import { Button } from "@fluentui/react-components";
import { useMsal } from "@azure/msal-react";

import { exportAudioUsageCsvApi, exportUsageAnalyticsCsvApi, exportUsageAnalyticsXlsxApi, getUsageAnalyticsApi, UsageAnalyticsParams } from "../../api/api";
import { getToken } from "../../authConfig";
import styles from "./Dashboard.module.css";
import { UsagePricingPanel } from "./UsagePricingPanel";
import { UsageAutomationPanel } from "./UsageAutomationPanel";
import { UsageChargebackPanel } from "./UsageChargebackPanel";
import { MissingPriceMapping } from "../../api/models";

type Option = { value: string; label: string };
type Breakdown = {
    key: string; label: string; requests: number; input_tokens: number;
    output_tokens: number; reasoning_tokens: number; total_tokens: number;
    estimated_cost_usd: number; pricing_coverage_percent: number;
    usage_coverage_percent: number; model_calls: number;
};
type DocumentBreakdown = {
    key: string; label: string; documents: number; processed_pages: number;
    processing_duration_ms: number;
};
type AudioBreakdown = {
    key: string; label: string; requests: number; transcription_seconds: number;
    speech_characters: number; latency_ms: number; estimated_cost_usd: number;
    unpriced_requests: number; successful_requests: number; failed_requests: number;
    billed_transcription_seconds: number;
};
type AnalyticsData = {
    scope: string;
    period: { from: string; to: string; bucket: string };
    overview: {
        requests: number; input_tokens: number; output_tokens: number;
        reasoning_tokens: number; total_tokens: number; documents: number;
        processed_pages: number; processing_duration_ms: number;
        estimated_cost_usd: number; pricing_coverage_percent: number;
        priced_tokens: number; unpriced_tokens: number;
        priced_model_calls: number; unpriced_model_calls: number;
        model_calls: number; reported_model_calls: number; unavailable_model_calls: number;
        usage_coverage_percent: number;
        audio_requests: number; audio_successful_requests: number; audio_failed_requests: number;
        audio_failure_rate_percent: number; transcription_requests: number;
        duration_known_transcriptions: number; duration_coverage_percent: number;
        transcription_seconds: number; billed_transcription_seconds: number; speech_characters: number;
        audio_input_bytes: number; audio_output_bytes: number; audio_latency_ms: number;
        audio_estimated_cost_usd: number; unpriced_audio_requests: number;
    };
    timeline: Array<Record<string, number | string>>;
    breakdowns: Record<string, Breakdown[]>;
    document_breakdowns: Record<string, DocumentBreakdown[]>;
    document_providers: Array<{
        key: string; label: string; documents: number; processed_pages: number;
        processing_duration_ms: number;
    }>;
    filter_options: Record<string, Option[]>;
    document_filter_options: Record<string, Option[]>;
    audio_breakdowns: Record<string, AudioBreakdown[]>;
};

interface Props {
    disabled?: boolean;
    className?: string;
    dialogRef?: React.RefObject<HTMLDivElement>;
    teamId?: string;
    teamName?: string;
    canViewSystem?: boolean;
    canViewTeam?: boolean;
    canManagePricing?: boolean;
    controlledOpen?: boolean;
    onControlledClose?: () => void;
    hideLauncher?: boolean;
}

const number = new Intl.NumberFormat("en-US");
const dateValue = (date: Date) => date.toISOString().slice(0, 10);

function MetricCard({ icon, label, value, loading }: {
    icon: React.ReactNode; label: string; value: number | string; loading: boolean;
}) {
    return (
        <Paper variant="outlined" sx={{ p: 2.25, borderRadius: 3, minWidth: 170, flex: 1 }}>
            <Stack direction="row" alignItems="center" spacing={1.5}>
                <Box sx={{ color: "primary.main", bgcolor: "action.hover", borderRadius: 2, p: 1, display: "flex" }}>{icon}</Box>
                <Box>
                    <Typography variant="caption" color="text.secondary" fontWeight={700}>{label}</Typography>
                    {loading ? <Skeleton width={90} /> : <Typography variant="h5" fontWeight={800}>{typeof value === "number" ? number.format(value) : value}</Typography>}
                </Box>
            </Stack>
        </Paper>
    );
}

function BreakdownTable({ title, rows, cost = false }: { title: string; rows: Breakdown[]; cost?: boolean }) {
    const chipSx = {
        width: "100%",
        fontVariantNumeric: "tabular-nums",
        "& .MuiChip-label": { width: "100%", textAlign: "center" }
    } as const;
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: "hidden" }}>
            <Typography sx={{ px: 2.5, py: 2, fontWeight: 800, borderBottom: "1px solid", borderColor: "divider" }}>{title}</Typography>
            {rows.length === 0 ? <Typography color="text.secondary" sx={{ p: 3 }}>No usage in this period.</Typography> : rows.slice(0, 10).map(row => (
                <Box key={row.key} sx={{
                    display: "grid",
                    gridTemplateColumns: { xs: "minmax(0, 1fr) 140px", sm: "minmax(140px, 1fr) 128px 112px 160px" },
                    alignItems: "center",
                    columnGap: 1.5,
                    rowGap: 1,
                    px: 2.5,
                    py: 1.5,
                    borderBottom: "1px solid",
                    borderColor: "divider"
                }}>
                    <Typography noWrap title={row.label}>{row.label}</Typography>
                    <Chip size="small" label={`${number.format(row.requests)} requests`} variant="outlined" sx={chipSx} />
                    <Typography textAlign="right" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>
                        {cost ? `$${row.estimated_cost_usd.toFixed(4)}` : number.format(row.total_tokens)}
                    </Typography>
                    {!cost && <Chip size="small" color={row.usage_coverage_percent === 100 ? "success" : "warning"} label={`${row.usage_coverage_percent}% metered`} sx={chipSx} />}
                    {cost && <Chip size="small" color={row.pricing_coverage_percent === 100 ? "success" : "warning"} label={`${row.pricing_coverage_percent}% priced`} sx={chipSx} />}
                </Box>
            ))}
        </Paper>
    );
}

function DocumentBreakdownTable({ title, rows }: { title: string; rows: DocumentBreakdown[] }) {
    return (
        <Paper variant="outlined" sx={{ borderRadius: 3, overflow: "hidden" }}>
            <Typography sx={{ px: 2.5, py: 2, fontWeight: 800, borderBottom: "1px solid", borderColor: "divider" }}>{title}</Typography>
            {rows.length === 0 ? <Typography color="text.secondary" sx={{ p: 3 }}>No processing usage in this period.</Typography> : rows.slice(0, 10).map(row => (
                <Box key={row.key} sx={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) 150px 110px", alignItems: "center", gap: 1.5, px: 2.5, py: 1.5, borderBottom: "1px solid", borderColor: "divider" }}>
                    <Typography noWrap title={row.label}>{row.label}</Typography>
                    <Chip size="small" label={`${number.format(row.documents)} documents`} variant="outlined" sx={{ width: "100%", fontVariantNumeric: "tabular-nums" }} />
                    <Typography textAlign="right" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>{number.format(row.processed_pages)} pages</Typography>
                </Box>
            ))}
        </Paper>
    );
}

function AudioBreakdownTable({ title, rows }: { title: string; rows: AudioBreakdown[] }) {
    return <Paper variant="outlined" sx={{ borderRadius: 3, overflow: "hidden" }}>
        <Typography sx={{ px: 2.5, py: 2, fontWeight: 800, borderBottom: "1px solid", borderColor: "divider" }}>{title}</Typography>
        {rows.length === 0 ? <Typography color="text.secondary" sx={{ p: 3 }}>No audio usage in this period.</Typography> : rows.slice(0, 10).map(row => <Box key={row.key} sx={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr) 128px 112px 112px", alignItems: "center", gap: 1.5, px: 2.5, py: 1.5, borderBottom: "1px solid", borderColor: "divider" }}>
            <Typography noWrap title={row.label}>{row.label}</Typography>
            <Chip size="small" label={`${number.format(row.requests)} requests`} variant="outlined" sx={{ width: "100%", fontVariantNumeric: "tabular-nums" }} />
            <Typography textAlign="right" color={row.failed_requests ? "error.main" : "text.secondary"} sx={{ fontVariantNumeric: "tabular-nums" }}>{number.format(row.failed_requests)} failed</Typography>
            <Typography textAlign="right" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>${row.estimated_cost_usd.toFixed(4)}</Typography>
        </Box>)}
    </Paper>;
}

export const Dashboard: React.FC<Props> = ({
    disabled, dialogRef, className, teamId = "", teamName = "",
    canViewSystem = false, canViewTeam = false, canManagePricing = false, controlledOpen,
    onControlledClose, hideLauncher = false
}) => {
    const client = useMsal().instance;
    const [open, setOpen] = useState(false);
    const dialogOpen = controlledOpen ?? open;
    const closeDialog = () => controlledOpen === undefined ? setOpen(false) : onControlledClose?.();
    const [tab, setTab] = useState<"tokens" | "cost" | "documents" | "audio" | "pricing" | "chargeback" | "automation">("tokens");
    const [pricePrefill, setPricePrefill] = useState<MissingPriceMapping | null>(null);
    const [scope, setScope] = useState<UsageAnalyticsParams["scope"]>(canViewSystem ? "system" : canViewTeam && teamId ? "team" : "personal");
    const [from, setFrom] = useState(dateValue(new Date(Date.now() - 29 * 86400000)));
    const [to, setTo] = useState(dateValue(new Date()));
    const [bucket, setBucket] = useState<"day" | "week" | "month">("day");
    const [agentId, setAgentId] = useState("");
    const [selectedTeamId, setSelectedTeamId] = useState("");
    const [userId, setUserId] = useState("");
    const [provider, setProvider] = useState("");
    const [model, setModel] = useState("");
    const [profileId, setProfileId] = useState("");
    const [routeType, setRouteType] = useState("");
    const [requestMode, setRequestMode] = useState("");
    const [fileType, setFileType] = useState("");
    const [documentScope, setDocumentScope] = useState("");
    const [data, setData] = useState<AnalyticsData | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [autoRefresh, setAutoRefresh] = useState(false);
    const [exporting, setExporting] = useState(false);
    const loadSequence = useRef(0);
    const loadRef = useRef<() => Promise<void>>(async () => undefined);

    const analyticsParams = (): UsageAnalyticsParams => ({
        scope,
        team_id: scope === "team" ? teamId : selectedTeamId || undefined,
        user_id: scope !== "personal" ? userId || undefined : undefined,
        from, to, bucket,
        agent_id: agentId || undefined,
        provider: provider || undefined,
        model: model || undefined,
        profile_id: profileId || undefined,
        route_type: routeType || undefined,
        agent_mode: requestMode || undefined,
        file_type: fileType || undefined,
        document_scope: documentScope || undefined
    });

    const load = async () => {
        if (tab === "pricing" || tab === "chargeback" || tab === "automation") return;
        const sequence = ++loadSequence.current;
        setLoading(true);
        setData(null);
        setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            const result = await getUsageAnalyticsApi(token, analyticsParams());
            if (sequence !== loadSequence.current) return;
            setData(result);
        } catch (reason) {
            if (sequence !== loadSequence.current) return;
            setError(reason instanceof Error ? reason.message : "Unable to load usage analytics");
        } finally {
            if (sequence === loadSequence.current) setLoading(false);
        }
    };

    loadRef.current = load;

    useEffect(() => {
        const scopeIsAllowed = scope === "personal" || (scope === "system" && canViewSystem) || (scope === "team" && canViewTeam && Boolean(teamId));
        if (scopeIsAllowed) return;
        loadSequence.current += 1;
        setScope("personal");
        setSelectedTeamId("");
        setUserId("");
        setData(null);
    }, [scope, canViewSystem, canViewTeam, teamId]);

    useEffect(() => { if (dialogOpen) void load(); }, [dialogOpen, tab, scope, from, to, bucket, selectedTeamId, userId, agentId, provider, model, profileId, routeType, requestMode, fileType, documentScope]);

    useEffect(() => {
        if (!dialogOpen || !autoRefresh) return;
        const interval = window.setInterval(() => {
            void loadRef.current();
        }, 30_000);
        return () => window.clearInterval(interval);
    }, [dialogOpen, autoRefresh]);

    const overview = data?.overview ?? {
        requests: 0, input_tokens: 0, output_tokens: 0, reasoning_tokens: 0,
        total_tokens: 0, documents: 0, processed_pages: 0, processing_duration_ms: 0,
        estimated_cost_usd: 0, pricing_coverage_percent: 0, priced_tokens: 0,
        unpriced_tokens: 0, priced_model_calls: 0, unpriced_model_calls: 0,
        model_calls: 0, reported_model_calls: 0, unavailable_model_calls: 0,
        usage_coverage_percent: 0,
        audio_requests: 0, audio_successful_requests: 0, audio_failed_requests: 0,
        audio_failure_rate_percent: 0, transcription_requests: 0,
        duration_known_transcriptions: 0, duration_coverage_percent: 0,
        transcription_seconds: 0, billed_transcription_seconds: 0, speech_characters: 0,
        audio_input_bytes: 0, audio_output_bytes: 0, audio_latency_ms: 0,
        audio_estimated_cost_usd: 0, unpriced_audio_requests: 0
    };
    const series = useMemo(() => tab === "cost"
        ? [{ dataKey: "estimated_cost_usd", label: "Estimated cost (USD)", color: "#b45309" }]
        : tab === "tokens"
            ? [{ dataKey: "input_tokens", label: "Input", color: "#2563eb" }, { dataKey: "output_tokens", label: "Output", color: "#7c3aed" }]
            : tab === "documents"
                ? [{ dataKey: "processed_pages", label: "Processed pages", color: "#0f766e" }]
                : [{ dataKey: "audio_requests", label: "Audio requests", color: "#0369a1" }], [tab]);
    const options = (kind: string) => (tab === "documents" ? data?.document_filter_options?.[kind] : data?.filter_options?.[kind]) ?? [];
    const hasElevatedAnalyticsAccess = canViewSystem || canViewTeam;
    const dashboardLabel = hasElevatedAnalyticsAccess ? "Usage Analytics" : "My Usage";
    const dialogTitle = scope === "personal" ? "My Usage" : "Usage Analytics";
    const isManagementTab = tab === "pricing" || tab === "chargeback" || tab === "automation";

    const download = (blob: Blob, filename: string) => {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
        URL.revokeObjectURL(url);
    };

    const exportCsv = async () => {
        setExporting(true); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            const blob = tab === "audio" ? await exportAudioUsageCsvApi(token, analyticsParams()) : await exportUsageAnalyticsCsvApi(token, analyticsParams());
            download(blob, `${tab === "audio" ? "audio-usage" : "usage-cost"}-${from}-${to}.csv`);
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to export CSV");
        } finally { setExporting(false); }
    };

    const exportPdf = async () => {
        if (!data) return;
        setExporting(true); setError("");
        try {
            const { jsPDF } = await import("jspdf");
            const pdf = new jsPDF();
            pdf.setFontSize(18); pdf.text("NexoraAI Usage & Cost Report", 14, 18);
            pdf.setFontSize(10); pdf.text(`Scope: ${scope}   Period: ${from} to ${to}   Currency: USD`, 14, 27);
            pdf.text("Costs are estimates from the versioned Price Catalog, not provider invoices.", 14, 34);
            pdf.setFontSize(13); pdf.text("Summary", 14, 46);
            pdf.setFontSize(10);
            pdf.text(`Requests: ${number.format(overview.requests)} | Model calls: ${number.format(overview.model_calls)}`, 14, 54);
            pdf.text(`Total tokens: ${number.format(overview.total_tokens)}`, 14, 61);
            pdf.text(`Estimated cost: ${overview.model_calls > 0 && overview.priced_model_calls === 0 ? "Unpriced" : `$${overview.estimated_cost_usd.toFixed(6)}`}`, 14, 68);
            pdf.text(`Usage coverage: ${overview.usage_coverage_percent}% | Pricing coverage: ${overview.pricing_coverage_percent}%`, 14, 75);
            pdf.text(`Reported model calls: ${number.format(overview.reported_model_calls)} | Without usage: ${number.format(overview.unavailable_model_calls)}`, 14, 82);
            pdf.text(`Unpriced tokens: ${number.format(overview.unpriced_tokens)} (${number.format(overview.unpriced_model_calls)} calls)`, 14, 89);
            pdf.text(`Documents: ${number.format(overview.documents)} | Processed pages: ${number.format(overview.processed_pages)}`, 14, 96);
            pdf.text(`Audio: ${number.format(overview.audio_requests)} requests | ${(overview.transcription_seconds / 60).toFixed(2)} measured minutes | ${overview.audio_failed_requests} failed`, 14, 103);
            pdf.text(`Audio duration coverage: ${overview.duration_coverage_percent}% | Estimated audio cost: ${overview.audio_successful_requests > 0 && overview.unpriced_audio_requests >= overview.audio_successful_requests ? "Unpriced" : `$${overview.audio_estimated_cost_usd.toFixed(6)}`}`, 14, 110);
            let y = 123;
            const addSection = (title: string, rows: Breakdown[]) => {
                if (y > 245) { pdf.addPage(); y = 18; }
                pdf.setFontSize(13); pdf.text(title, 14, y); y += 8; pdf.setFontSize(9);
                rows.slice(0, 8).forEach(row => {
                    if (y > 280) { pdf.addPage(); y = 18; }
                    pdf.text(`${row.label}: ${number.format(row.total_tokens)} tokens | $${row.estimated_cost_usd.toFixed(6)} | ${row.pricing_coverage_percent}% priced`, 14, y);
                    y += 6;
                });
                y += 5;
            };
            addSection("Teams — estimated allocation", data.breakdowns.teams ?? []);
            addSection("Agent modes", data.breakdowns.modes ?? []);
            addSection("LLM routes", data.breakdowns.routes ?? []);
            addSection("Models", data.breakdowns.models ?? []);
            pdf.save(`usage-cost-${from}-${to}.pdf`);
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to export PDF");
        } finally { setExporting(false); }
    };

    const exportXlsx = async () => {
        setExporting(true); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            const blob = await exportUsageAnalyticsXlsxApi(token, analyticsParams());
            download(blob, `usage-cost-${from}-${to}.xlsx`);
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to export Excel report");
        } finally { setExporting(false); }
    };

    return (
        <Box>
            {!hideLauncher && (
                <div className={`${styles.container} ${className ?? ""}`} ref={dialogRef}>
                    <Button icon={<AnalyticsOutlinedIcon />} className="buttonText" onClick={() => setOpen(true)} disabled={disabled}>{dashboardLabel}</Button>
                </div>
            )}
            <Dialog
                open={dialogOpen}
                onClose={(_event, reason) => {
                    if (reason === "backdropClick") return;
                    closeDialog();
                }}
                maxWidth={false}
                PaperProps={{ sx: { width: "94vw", height: "92vh", borderRadius: 3 } }}
            >
                <DialogTitle sx={{ borderBottom: "1px solid", borderColor: "divider", py: 2.25 }}>
                    <Stack direction={{ xs: "column", md: "row" }} alignItems={{ xs: "stretch", md: "center" }} justifyContent="space-between" gap={2}>
                        <Box>
                            <Typography variant="h5" fontWeight={850}>{dialogTitle}</Typography>
                            <Typography variant="body2" color="text.secondary">
                                {scope === "personal"
                                    ? "Your LLM, document, and audio activity without storing prompt, response, transcript, or audio content."
                                    : "LLM, document, and audio activity without storing prompt, response, transcript, or audio content."}
                            </Typography>
                        </Box>
                        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                            <MuiButton
                                variant={autoRefresh ? "contained" : "outlined"}
                                startIcon={<AutorenewIcon />}
                                onClick={() => setAutoRefresh(current => !current)}
                            >
                                Auto refresh: {autoRefresh ? "On (30s)" : "Off"}
                            </MuiButton>
                            {!isManagementTab && <MuiButton variant="outlined" startIcon={<DownloadIcon />} onClick={() => void exportCsv()} disabled={loading || exporting}>Raw CSV</MuiButton>}
                            {(tab === "tokens" || tab === "cost") && <MuiButton variant="outlined" startIcon={<GridOnIcon />} onClick={() => void exportXlsx()} disabled={loading || exporting}>Excel report</MuiButton>}
                            {!isManagementTab && <MuiButton variant="outlined" startIcon={<PictureAsPdfIcon />} onClick={() => void exportPdf()} disabled={loading || exporting || !data}>PDF report</MuiButton>}
                            {!isManagementTab && <MuiButton variant="outlined" startIcon={<RefreshIcon />} onClick={() => void load()} disabled={loading}>
                                Refresh
                            </MuiButton>}
                            <MuiButton startIcon={<CloseIcon />} onClick={closeDialog}>
                                Close
                            </MuiButton>
                        </Stack>
                    </Stack>
                </DialogTitle>
                <DialogContent sx={{ bgcolor: "#f7f8fb", p: 3 }}>
                    <Stack spacing={3}>
                        {!isManagementTab && <Paper variant="outlined" sx={{ p: 2, borderRadius: 3 }}>
                            <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap>
                                {hasElevatedAnalyticsAccess ? (
                                    <FormControl size="small" sx={{ minWidth: 160 }}>
                                        <InputLabel>View</InputLabel>
                                        <Select value={scope} label="View" onChange={event => {
                                            setScope(event.target.value as UsageAnalyticsParams["scope"]);
                                            setSelectedTeamId("");
                                            setUserId("");
                                        }}>
                                            {canViewSystem && <MenuItem value="system">Entire system</MenuItem>}
                                            {canViewTeam && teamId && <MenuItem value="team">Team: {teamName || teamId}</MenuItem>}
                                            <MenuItem value="personal">My usage</MenuItem>
                                        </Select>
                                    </FormControl>
                                ) : (
                                    <Chip label="My usage" color="primary" variant="outlined" />
                                )}
                                <TextField size="small" type="date" label="From" value={from} onChange={event => setFrom(event.target.value)} InputLabelProps={{ shrink: true }} />
                                <TextField size="small" type="date" label="To" value={to} onChange={event => setTo(event.target.value)} InputLabelProps={{ shrink: true }} />
                                <FormControl size="small" sx={{ minWidth: 110 }}><InputLabel>Bucket</InputLabel><Select value={bucket} label="Bucket" onChange={event => setBucket(event.target.value as typeof bucket)}><MenuItem value="day">Daily</MenuItem><MenuItem value="week">Weekly</MenuItem><MenuItem value="month">Monthly</MenuItem></Select></FormControl>
                                {scope === "system" && <FormControl size="small" sx={{ minWidth: 150 }}><InputLabel>Team</InputLabel><Select value={selectedTeamId} label="Team" onChange={event => { setSelectedTeamId(event.target.value); setUserId(""); }}><MenuItem value="">All teams</MenuItem>{options("teams").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>}
                                {scope !== "personal" && <FormControl size="small" sx={{ minWidth: 150 }}><InputLabel>User</InputLabel><Select value={userId} label="User" onChange={event => setUserId(event.target.value)}><MenuItem value="">All users</MenuItem>{options("users").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>}
                                {(tab === "tokens" || tab === "cost") && <FormControl size="small" sx={{ minWidth: 150 }}><InputLabel>Agent</InputLabel><Select value={agentId} label="Agent" onChange={event => setAgentId(event.target.value)}><MenuItem value="">All agents</MenuItem>{options("agents").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>}
                                {(tab === "tokens" || tab === "cost") && <FormControl size="small" sx={{ minWidth: 170 }}><InputLabel>LLM route</InputLabel><Select value={routeType} label="LLM route" onChange={event => setRouteType(event.target.value)}><MenuItem value="">All routes</MenuItem>{options("routes").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>}
                                {(tab === "tokens" || tab === "cost") && <FormControl size="small" sx={{ minWidth: 170 }}><InputLabel>Agent mode</InputLabel><Select value={requestMode} label="Agent mode" onChange={event => setRequestMode(event.target.value)}><MenuItem value="">All modes</MenuItem>{options("modes").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>}
                                {tab !== "audio" && <FormControl size="small" sx={{ minWidth: 150 }}><InputLabel>Provider</InputLabel><Select value={provider} label="Provider" onChange={event => setProvider(event.target.value)}><MenuItem value="">All providers</MenuItem>{options("providers").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>}
                                {tab !== "documents" && tab !== "audio" ? (
                                    <FormControl size="small" sx={{ minWidth: 170 }}><InputLabel>Model</InputLabel><Select value={model} label="Model" onChange={event => setModel(event.target.value)}><MenuItem value="">All models</MenuItem>{options("models").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>
                                ) : tab === "documents" ? (
                                    <>
                                        <FormControl size="small" sx={{ minWidth: 170 }}><InputLabel>Profile</InputLabel><Select value={profileId} label="Profile" onChange={event => setProfileId(event.target.value)}><MenuItem value="">All profiles</MenuItem>{options("profiles").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>
                                        <FormControl size="small" sx={{ minWidth: 140 }}><InputLabel>File type</InputLabel><Select value={fileType} label="File type" onChange={event => setFileType(event.target.value)}><MenuItem value="">All file types</MenuItem>{options("file_types").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>
                                        <FormControl size="small" sx={{ minWidth: 140 }}><InputLabel>Document scope</InputLabel><Select value={documentScope} label="Document scope" onChange={event => setDocumentScope(event.target.value)}><MenuItem value="">All scopes</MenuItem>{options("scopes").map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}</Select></FormControl>
                                    </>
                                ) : null}
                            </Stack>
                        </Paper>}
                        {error && <Alert severity="error">{error}</Alert>}
                        <Tabs value={tab} onChange={(_, value) => {
                            setTab(value);
                            setAgentId("");
                            setProvider("");
                            setModel("");
                            setProfileId("");
                            setRouteType("");
                            setRequestMode("");
                            setFileType("");
                            setDocumentScope("");
                        }}><Tab value="tokens" label="LLM tokens" /><Tab value="cost" label="Cost (USD)" /><Tab value="documents" label="Document processing" /><Tab value="audio" label="Audio" />{canManagePricing && <Tab value="pricing" label="Price catalog" />}{canManagePricing && <Tab value="chargeback" label="Chargeback" />}{canManagePricing && <Tab value="automation" label="Reports & alerts" />}</Tabs>
                        {tab === "pricing" ? <UsagePricingPanel visible={dialogOpen && tab === "pricing"} suggestions={data?.filter_options} prefill={pricePrefill} onPrefillConsumed={() => setPricePrefill(null)} /> : tab === "chargeback" ? <UsageChargebackPanel visible={dialogOpen && tab === "chargeback"} onCreatePrice={mapping => { setPricePrefill(mapping); setTab("pricing"); }} /> : tab === "automation" ? <UsageAutomationPanel visible={dialogOpen && tab === "automation"} /> : <>
                        <Stack direction="row" gap={2} flexWrap="wrap">
                            {tab === "tokens" ? <>
                                <MetricCard icon={<AutoAwesomeOutlinedIcon />} label="Requests" value={overview.requests} loading={loading} />
                                <MetricCard icon={<AnalyticsOutlinedIcon />} label="Model calls" value={overview.model_calls} loading={loading} />
                                <MetricCard icon={<InputOutlinedIcon />} label="Input tokens" value={overview.input_tokens} loading={loading} />
                                <MetricCard icon={<OutputOutlinedIcon />} label="Output tokens" value={overview.output_tokens} loading={loading} />
                                <MetricCard icon={<AnalyticsOutlinedIcon />} label="Total tokens" value={overview.total_tokens} loading={loading} />
                                <MetricCard icon={<AutoAwesomeOutlinedIcon />} label="Usage coverage" value={`${overview.usage_coverage_percent}%`} loading={loading} />
                            </> : tab === "cost" ? <>
                                <MetricCard icon={<AnalyticsOutlinedIcon />} label="Estimated cost (USD)" value={overview.model_calls > 0 && overview.priced_model_calls === 0 ? "Unpriced" : `$${overview.estimated_cost_usd.toFixed(6)}`} loading={loading} />
                                <MetricCard icon={<AutoAwesomeOutlinedIcon />} label="Pricing coverage" value={`${overview.pricing_coverage_percent}%`} loading={loading} />
                                <MetricCard icon={<AutoAwesomeOutlinedIcon />} label="Usage coverage" value={`${overview.usage_coverage_percent}%`} loading={loading} />
                                <MetricCard icon={<InputOutlinedIcon />} label="Unpriced tokens" value={overview.unpriced_tokens} loading={loading} />
                                <MetricCard icon={<OutputOutlinedIcon />} label="Unpriced calls" value={overview.unpriced_model_calls} loading={loading} />
                            </> : tab === "documents" ? <>
                                <MetricCard icon={<DescriptionOutlinedIcon />} label="Documents" value={overview.documents} loading={loading} />
                                <MetricCard icon={<AnalyticsOutlinedIcon />} label="Processed pages" value={overview.processed_pages} loading={loading} />
                            </> : <>
                                <MetricCard icon={<GraphicEqIcon />} label="Audio requests" value={overview.audio_requests} loading={loading} />
                                <MetricCard icon={<InputOutlinedIcon />} label="Measured transcription minutes" value={(overview.transcription_seconds / 60).toFixed(2)} loading={loading} />
                                <MetricCard icon={<OutputOutlinedIcon />} label="Failed requests" value={`${overview.audio_failed_requests} (${overview.audio_failure_rate_percent}%)`} loading={loading} />
                                <MetricCard icon={<AutoAwesomeOutlinedIcon />} label="Duration coverage" value={`${overview.duration_coverage_percent}%`} loading={loading} />
                                <MetricCard icon={<AnalyticsOutlinedIcon />} label="Estimated cost (USD)" value={overview.audio_successful_requests > 0 && overview.unpriced_audio_requests >= overview.audio_successful_requests ? "Unpriced" : `$${overview.audio_estimated_cost_usd.toFixed(6)}`} loading={loading} />
                            </>}
                        </Stack>
                        {(tab === "tokens" || tab === "cost") && <Alert severity={overview.model_calls === 0 ? "info" : overview.usage_coverage_percent === 100 && (tab !== "cost" || overview.pricing_coverage_percent === 100) ? "success" : "warning"}>
                            Usage coverage shows model calls with reported token data. Pricing coverage shows tokens matched to the versioned Price Catalog. Estimated cost is not a provider invoice or a closed chargeback amount.
                        </Alert>}
                        {tab === "audio" && <Alert severity={overview.transcription_requests === 0 || overview.duration_coverage_percent === 100 ? "info" : "warning"}>Measured duration is determined by the server before transcription. Billed duration prefers provider-reported usage and otherwise uses measured duration. Duration coverage below 100% means some legacy or unreadable files have unknown length.</Alert>}
                        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
                            <Typography fontWeight={800} mb={1}>{tab === "cost" ? "Estimated cost over time" : tab === "tokens" ? "Token usage over time" : tab === "documents" ? "Processed pages over time" : "Audio requests over time"}</Typography>
                            {loading ? <Skeleton height={320} /> : <BarChart height={320} dataset={data?.timeline ?? []} xAxis={[{ scaleType: "band", dataKey: "period" }]} series={series as any} />}
                        </Paper>
                        {tab === "tokens" || tab === "cost" ? (
                            <Stack spacing={2.5}>
                                <Box>
                                    <Typography variant="h6" fontWeight={850} mb={1.25}>Model and routing</Typography>
                                    <Box display="grid" gridTemplateColumns={{ xs: "1fr", lg: "1fr 1fr" }} gap={2}>
                                        <BreakdownTable title="Models" rows={data?.breakdowns?.models ?? []} cost={tab === "cost"} />
                                        <BreakdownTable title="Providers" rows={data?.breakdowns?.providers ?? []} cost={tab === "cost"} />
                                        <BreakdownTable title="LLM routes" rows={data?.breakdowns?.routes ?? []} cost={tab === "cost"} />
                                        <BreakdownTable title="LLM profiles" rows={data?.breakdowns?.profiles ?? []} cost={tab === "cost"} />
                                    </Box>
                                </Box>
                                <Box>
                                    <Typography variant="h6" fontWeight={850} mb={1.25}>Agent context</Typography>
                                    <Box display="grid" gridTemplateColumns={{ xs: "1fr", lg: "1fr 1fr" }} gap={2}>
                                        <BreakdownTable title="Agent modes" rows={data?.breakdowns?.modes ?? []} cost={tab === "cost"} />
                                        <BreakdownTable title="Agents" rows={data?.breakdowns?.agents ?? []} cost={tab === "cost"} />
                                    </Box>
                                </Box>
                                <Box>
                                    <Typography variant="h6" fontWeight={850} mb={1.25}>{tab === "cost" ? "Ownership and estimated allocation" : "Ownership"}</Typography>
                                    <Box display="grid" gridTemplateColumns={{ xs: "1fr", lg: "1fr 1fr" }} gap={2}>
                                        <BreakdownTable title={tab === "cost" ? "Teams — estimated allocation" : "Teams"} rows={data?.breakdowns?.teams ?? []} cost={tab === "cost"} />
                                        {scope !== "personal" && <BreakdownTable title="Users" rows={data?.breakdowns?.users ?? []} cost={tab === "cost"} />}
                                    </Box>
                                </Box>
                            </Stack>
                        ) : tab === "documents" ? (
                            <Box display="grid" gridTemplateColumns={{ xs: "1fr", lg: "1fr 1fr" }} gap={2}>
                                <DocumentBreakdownTable title="Processing providers" rows={data?.document_breakdowns?.providers ?? data?.document_providers ?? []} />
                                <DocumentBreakdownTable title="Processing profiles" rows={data?.document_breakdowns?.profiles ?? []} />
                                <DocumentBreakdownTable title="File types" rows={data?.document_breakdowns?.file_types ?? []} />
                                <DocumentBreakdownTable title="Document scopes" rows={data?.document_breakdowns?.scopes ?? []} />
                                {scope === "system" && <DocumentBreakdownTable title="Teams" rows={data?.document_breakdowns?.teams ?? []} />}
                                {scope !== "personal" && <DocumentBreakdownTable title="Users" rows={data?.document_breakdowns?.users ?? []} />}
                            </Box>
                        ) : (
                            <Box display="grid" gridTemplateColumns={{ xs: "1fr", lg: "1fr 1fr" }} gap={2}>
                                <AudioBreakdownTable title="Operations" rows={data?.audio_breakdowns?.operations ?? []} />
                                <AudioBreakdownTable title="Models" rows={data?.audio_breakdowns?.models ?? []} />
                                <AudioBreakdownTable title="Providers" rows={data?.audio_breakdowns?.providers ?? []} />
                                <AudioBreakdownTable title="Profiles" rows={data?.audio_breakdowns?.profiles ?? []} />
                                {scope === "system" && <AudioBreakdownTable title="Teams" rows={data?.audio_breakdowns?.teams ?? []} />}
                                {scope !== "personal" && <AudioBreakdownTable title="Users" rows={data?.audio_breakdowns?.users ?? []} />}
                            </Box>
                        )}</>}
                    </Stack>
                </DialogContent>
            </Dialog>
        </Box>
    );
};
