import { useCallback, useEffect, useMemo, useState } from "react";
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    CircularProgress,
    Collapse,
    Divider,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    IconButton,
    MenuItem,
    Paper,
    Stack,
    TextField,
    Tooltip,
    Typography
} from "@mui/material";
import ContentCopyOutlinedIcon from "@mui/icons-material/ContentCopyOutlined";
import ExpandLessIcon from "@mui/icons-material/ExpandLess";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import RefreshIcon from "@mui/icons-material/Refresh";
import TuneOutlinedIcon from "@mui/icons-material/TuneOutlined";
import { useMsal } from "@azure/msal-react";

import { listAgentAuditEventsApi, listAgentRunsApi, updateAgentAuditRetentionApi } from "../../api/api";
import { AgentAuditEvent, AgentRun, AgentRunStatus } from "../../api/models";
import { getToken } from "../../authConfig";

const STATUS_LABELS: Record<AgentRunStatus, string> = {
    completed: "Completed",
    failed: "Failed",
    cancelled: "Cancelled",
    blocked: "Blocked",
    incomplete: "Incomplete"
};

const statusColor = (status: AgentRunStatus) => {
    if (status === "completed") return "success" as const;
    if (status === "failed") return "error" as const;
    if (status === "cancelled" || status === "blocked" || status === "incomplete") return "warning" as const;
    return "default" as const;
};

const formatDuration = (durationMs?: number | null) => {
    if (durationMs === undefined || durationMs === null) return "—";
    if (durationMs < 1000) return `${Math.round(durationMs)} ms`;
    if (durationMs < 60_000) return `${(durationMs / 1000).toFixed(1)} s`;
    return `${Math.floor(durationMs / 60_000)}m ${Math.round((durationMs % 60_000) / 1000)}s`;
};

const formatCost = (value?: number | null) => {
    if (value === undefined || value === null) return "Unpriced";
    return `$${value.toFixed(6)}`;
};

const eventFacts = (event: AgentAuditEvent) => {
    const details = event.details ?? {};
    const facts: string[] = [];
    const duration = Number(details.duration_ms);
    if (Number.isFinite(duration)) facts.push(formatDuration(duration));
    if (details.iteration) facts.push(`Iteration ${String(details.iteration)}`);
    if (details.risk_level) facts.push(`Risk: ${String(details.risk_level)}`);
    if (details.result_count !== undefined) facts.push(`Results: ${String(details.result_count)}`);
    if (details.timing_scope === "retrieval_and_model_combined") facts.push("Combined retrieval + model timing");
    if (details.error_type) facts.push(`Error: ${String(details.error_type)}`);
    if (details.error_category) facts.push(`Category: ${String(details.error_category).replaceAll("_", " ")}`);
    if (Array.isArray(details.tool_calls) && details.tool_calls.length) {
        facts.push(`Requested: ${details.tool_calls.map(String).join(", ")}`);
    }
    if (Array.isArray(details.categories) && details.categories.length) {
        facts.push(`Guardrail: ${details.categories.map(String).join(", ")}`);
    }
    return facts.join(" · ");
};

function MetricCard({ label, value, tone = "default" }: { label: string; value: string | number; tone?: "default" | "error" | "warning" }) {
    return (
        <Card variant="outlined" sx={{ borderColor: tone === "error" ? "error.light" : tone === "warning" ? "warning.light" : "divider" }}>
            <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                <Typography variant="h5" fontWeight={700}>{value}</Typography>
                <Typography variant="body2" color="text.secondary">{label}</Typography>
            </CardContent>
        </Card>
    );
}

export function AgentAuditManagement() {
    const { instance } = useMsal();
    const [runs, setRuns] = useState<AgentRun[]>([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [agentId, setAgentId] = useState("");
    const [runId, setRunId] = useState("");
    const [parentRunId, setParentRunId] = useState("");
    const [actorId, setActorId] = useState("");
    const [status, setStatus] = useState("");
    const [executionContext, setExecutionContext] = useState("");
    const [hours, setHours] = useState(24);
    const [retentionDays, setRetentionDays] = useState(90);
    const [retentionDraft, setRetentionDraft] = useState(90);
    const [retentionConfirmOpen, setRetentionConfirmOpen] = useState(false);
    const [retentionSaving, setRetentionSaving] = useState(false);
    const [message, setMessage] = useState("");
    const [userDirectory, setUserDirectory] = useState<Record<string, { id: string; name: string; email?: string | null }>>({});
    const [agentDirectory, setAgentDirectory] = useState<Record<string, { id: string; name: string }>>({});
    const [advancedFiltersOpen, setAdvancedFiltersOpen] = useState(false);
    const [expandedRunId, setExpandedRunId] = useState("");
    const [eventsByRun, setEventsByRun] = useState<Record<string, AgentAuditEvent[]>>({});
    const [timelineLoading, setTimelineLoading] = useState("");

    const load = useCallback(async (overrides: { run_id?: string; parent_run_id?: string } = {}) => {
        setLoading(true);
        setError("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const response = await listAgentRunsApi({
                run_id: overrides.run_id ?? runId.trim(),
                parent_run_id: overrides.parent_run_id ?? parentRunId.trim(),
                agent_id: agentId.trim(),
                actor_id: actorId.trim(),
                status,
                execution_context: executionContext,
                hours,
                limit: 250
            }, token);
            const loadedRuns = response.runs;
            setRetentionDays(response.retention_days);
            setRetentionDraft(response.retention_days);
            setRuns(loadedRuns);
            setUserDirectory(current => {
                const next = { ...current };
                loadedRuns.forEach(run => {
                    next[run.actor_id] = {
                        id: run.actor_id,
                        name: run.actor_name || "Unknown user",
                        email: run.actor_email
                    };
                });
                return next;
            });
            setAgentDirectory(current => {
                const next = { ...current };
                loadedRuns.forEach(run => {
                    next[run.agent_id] = {
                        id: run.agent_id,
                        name: run.agent_name || "System default"
                    };
                });
                return next;
            });
        } catch (value) {
            setError(value instanceof Error ? value.message : "Failed to load Agent Runs");
        } finally {
            setLoading(false);
        }
    }, [agentId, actorId, executionContext, hours, instance, parentRunId, runId, status]);

    useEffect(() => {
        void load();
    }, []);

    const summary = useMemo(() => ({
        total: runs.length,
        completed: runs.filter(run => run.status === "completed").length,
        failed: runs.filter(run => run.status === "failed").length,
        cancelled: runs.filter(run => run.status === "cancelled").length,
        attention: runs.filter(run => ["failed", "blocked", "incomplete"].includes(run.status)).length
    }), [runs]);

    const userOptions = useMemo(() => {
        return Object.values(userDirectory).sort((left, right) => left.name.localeCompare(right.name));
    }, [userDirectory]);

    const agentOptions = useMemo(() => {
        return Object.values(agentDirectory).sort((left, right) => left.name.localeCompare(right.name));
    }, [agentDirectory]);

    const toggleTimeline = async (run: AgentRun) => {
        if (expandedRunId === run.run_id) {
            setExpandedRunId("");
            return;
        }
        setExpandedRunId(run.run_id);
        if (eventsByRun[run.run_id]) return;
        setTimelineLoading(run.run_id);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const events = await listAgentAuditEventsApi({ run_id: run.run_id, hours: 720, limit: 1000 }, token);
            setEventsByRun(current => ({
                ...current,
                [run.run_id]: [...events].sort((left, right) => new Date(left.created_at).getTime() - new Date(right.created_at).getTime())
            }));
        } catch (value) {
            setError(value instanceof Error ? value.message : "Failed to load Run timeline");
        } finally {
            setTimelineLoading("");
        }
    };

    const showParentRun = (run: AgentRun) => {
        if (!run.parent_run_id) return;
        setRunId(run.parent_run_id);
        setParentRunId("");
        setAdvancedFiltersOpen(true);
        void load({ run_id: run.parent_run_id, parent_run_id: "" });
    };

    const showChildRuns = (run: AgentRun) => {
        setRunId("");
        setParentRunId(run.run_id);
        setAdvancedFiltersOpen(true);
        void load({ run_id: "", parent_run_id: run.run_id });
    };

    const saveRetention = async () => {
        setRetentionSaving(true);
        setError("");
        setMessage("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const savedDays = await updateAgentAuditRetentionApi(retentionDraft, token);
            setRetentionDays(savedDays);
            setRetentionDraft(savedDays);
            if (hours > savedDays * 24) setHours(savedDays * 24);
            setMessage(`Agent Run logs will be retained for ${savedDays} days.`);
            setRetentionConfirmOpen(false);
        } catch (value) {
            setError(value instanceof Error ? value.message : "Failed to update retention");
        } finally {
            setRetentionSaving(false);
        }
    };

    return (
        <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Stack direction={{ xs: "column", lg: "row" }} justifyContent="space-between" alignItems={{ xs: "stretch", lg: "center" }} gap={2}>
                <Box sx={{ minWidth: 0 }}>
                    <Typography variant="h6">Agent Runs</Typography>
                    <Typography variant="body2" color="text.secondary">
                        System-wide Agent operations and metadata-only timelines. Retained for {retentionDays} days. Prompts, tool arguments, outputs and credentials are not shown.
                    </Typography>
                </Box>
                <Stack
                    direction={{ xs: "column", sm: "row" }}
                    spacing={1}
                    alignItems="stretch"
                    sx={{ flexShrink: 0 }}
                >
                    <TextField
                        select
                        size="small"
                        label="Log retention"
                        value={retentionDraft}
                        onChange={event => setRetentionDraft(Number(event.target.value))}
                        sx={{
                            width: { xs: "100%", sm: 156 },
                            "& .MuiInputBase-root": { height: 40 }
                        }}
                    >
                        {[30, 60, 90, 180, 365].map(value => <MenuItem key={value} value={value}>{value} days</MenuItem>)}
                    </TextField>
                    <Button
                        variant="contained"
                        disabled={retentionDraft === retentionDays}
                        onClick={() => setRetentionConfirmOpen(true)}
                        sx={{ width: { xs: "100%", sm: 148 }, height: 40, whiteSpace: "nowrap" }}
                    >
                        Save retention
                    </Button>
                    <Button
                        startIcon={<RefreshIcon />}
                        variant="outlined"
                        onClick={() => void load()}
                        disabled={loading}
                        sx={{ width: { xs: "100%", sm: 148 }, height: 40, whiteSpace: "nowrap" }}
                    >
                        Refresh
                    </Button>
                </Stack>
            </Stack>

            <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 1.25 }}>
                <MetricCard label="Runs in view" value={summary.total} />
                <MetricCard label="Completed" value={summary.completed} />
                <MetricCard label="Failed" value={summary.failed} tone={summary.failed ? "error" : "default"} />
                <MetricCard label="Cancelled" value={summary.cancelled} tone={summary.cancelled ? "warning" : "default"} />
                <MetricCard label="Needs attention" value={summary.attention} tone={summary.attention ? "warning" : "default"} />
            </Box>

            <Paper variant="outlined" sx={{ p: 1.5 }}>
                <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "repeat(3, minmax(0, 1fr))" }, gap: 1 }}>
                    <TextField
                        select
                        size="small"
                        label="Agent"
                        value={agentId}
                        InputLabelProps={{ shrink: true }}
                        SelectProps={{
                            displayEmpty: true,
                            renderValue: selected => {
                                const value = String(selected ?? "");
                                return value ? agentDirectory[value]?.name ?? value : "All Agents";
                            }
                        }}
                        onChange={event => setAgentId(event.target.value)}
                    >
                        <MenuItem value="">All Agents</MenuItem>
                        {agentOptions.map(agent => <MenuItem key={agent.id} value={agent.id}>{agent.name}</MenuItem>)}
                    </TextField>
                    <TextField
                        select
                        size="small"
                        label="User"
                        value={actorId}
                        InputLabelProps={{ shrink: true }}
                        SelectProps={{
                            displayEmpty: true,
                            renderValue: selected => {
                                const value = String(selected ?? "");
                                return value ? userDirectory[value]?.name ?? value : "All users";
                            }
                        }}
                        onChange={event => setActorId(event.target.value)}
                    >
                        <MenuItem value="">All users</MenuItem>
                        {userOptions.map(user => (
                            <MenuItem key={user.id} value={user.id}>
                                <Box>
                                    <Typography variant="body2">{user.name}</Typography>
                                    {user.email && <Typography variant="caption" color="text.secondary">{user.email}</Typography>}
                                </Box>
                            </MenuItem>
                        ))}
                    </TextField>
                    <TextField
                        select
                        size="small"
                        label="Status"
                        value={status}
                        InputLabelProps={{ shrink: true }}
                        SelectProps={{
                            displayEmpty: true,
                            renderValue: selected => {
                                const value = String(selected ?? "") as AgentRunStatus | "";
                                return value ? STATUS_LABELS[value] : "All statuses";
                            }
                        }}
                        onChange={event => setStatus(event.target.value)}
                    >
                        <MenuItem value="">All statuses</MenuItem>
                        {Object.entries(STATUS_LABELS).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
                    </TextField>
                    <TextField
                        select
                        size="small"
                        label="Channel"
                        value={executionContext}
                        InputLabelProps={{ shrink: true }}
                        SelectProps={{
                            displayEmpty: true,
                            renderValue: selected => {
                                const value = String(selected ?? "");
                                return value ? value.replaceAll("_", " ") : "All channels";
                            }
                        }}
                        onChange={event => setExecutionContext(event.target.value)}
                    >
                        <MenuItem value="">All channels</MenuItem>
                        {["chat", "playground", "ask", "agent_api", "external_agent_api", "runtime"].map(value => (
                            <MenuItem key={value} value={value}>{value.replaceAll("_", " ")}</MenuItem>
                        ))}
                    </TextField>
                    <TextField select size="small" label="Time window" value={hours} onChange={event => setHours(Number(event.target.value))}>
                        <MenuItem value={1}>Last hour</MenuItem>
                        <MenuItem value={24}>Last 24 hours</MenuItem>
                        <MenuItem value={168}>Last 7 days</MenuItem>
                        <MenuItem value={720}>Last 30 days</MenuItem>
                        {retentionDays > 30 && <MenuItem value={retentionDays * 24}>Retention period ({retentionDays} days)</MenuItem>}
                    </TextField>
                </Box>
                <Collapse in={advancedFiltersOpen}>
                    <Stack spacing={1} sx={{ mt: 1, pt: 1, borderTop: 1, borderColor: "divider" }}>
                        <TextField
                            fullWidth
                            size="small"
                            label="Run ID"
                            placeholder="Paste a Run ID from an error, Trace or support case"
                            value={runId}
                            onChange={event => setRunId(event.target.value)}
                        />
                        {parentRunId && (
                            <Alert
                                severity="info"
                                action={<Button size="small" onClick={() => setParentRunId("")}>Clear</Button>}
                            >
                                Showing child Runs of {parentRunId}
                            </Alert>
                        )}
                    </Stack>
                </Collapse>
                <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" gap={1} mt={1.25}>
                    <Button
                        size="small"
                        color={runId || parentRunId ? "primary" : "inherit"}
                        startIcon={<TuneOutlinedIcon />}
                        endIcon={advancedFiltersOpen ? <ExpandLessIcon /> : <ExpandMoreIcon />}
                        onClick={() => setAdvancedFiltersOpen(value => !value)}
                    >
                        Advanced filters{runId ? " · Run ID active" : parentRunId ? " · Child Runs active" : ""}
                    </Button>
                    <Button variant="contained" onClick={() => void load()} disabled={loading}>Apply filters</Button>
                </Stack>
            </Paper>

            {error && <Alert severity="error" onClose={() => setError("")}>{error}</Alert>}
            {message && <Alert severity="success" onClose={() => setMessage("")}>{message}</Alert>}
            {loading ? (
                <Box textAlign="center" py={6}><CircularProgress /></Box>
            ) : (
                <Stack spacing={1.25}>
                    {runs.map(run => (
                        <Paper key={run.run_id} variant="outlined" sx={{ overflow: "hidden" }}>
                            <Box sx={{ p: 1.5 }}>
                                <Stack direction={{ xs: "column", lg: "row" }} gap={1.5} alignItems={{ lg: "center" }}>
                                    <Box sx={{ minWidth: 0, flex: "1 1 240px" }}>
                                        <Stack direction="row" spacing={1} alignItems="center">
                                            <Typography fontWeight={700} noWrap>{run.agent_name || "System default"}</Typography>
                                            {run.parent_run_id && <Chip size="small" variant="outlined" label="Sub-agent" />}
                                        </Stack>
                                        <Typography variant="caption" color="text.secondary" display="block" noWrap>
                                            {run.actor_name}{run.actor_email ? ` · ${run.actor_email}` : ""}{run.team_name ? ` · ${run.team_name}` : ""} · {run.execution_context.replaceAll("_", " ")}
                                        </Typography>
                                    </Box>
                                    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "repeat(2, minmax(90px, 1fr))", sm: "repeat(4, minmax(90px, auto))" }, gap: { xs: 1, lg: 2 }, alignItems: "center" }}>
                                        <Box>
                                            <Typography variant="caption" color="text.secondary">Duration</Typography>
                                            <Typography variant="body2" fontWeight={600}>{formatDuration(run.duration_ms)}</Typography>
                                        </Box>
                                        <Box>
                                            <Typography variant="caption" color="text.secondary">Tokens</Typography>
                                            <Typography variant="body2" fontWeight={600}>{run.usage ? run.usage.total_tokens.toLocaleString() : "—"}</Typography>
                                        </Box>
                                        <Box>
                                            <Typography variant="caption" color="text.secondary">Est. cost</Typography>
                                            <Typography variant="body2" fontWeight={600}>{formatCost(run.usage?.estimated_cost_usd)}</Typography>
                                        </Box>
                                        <Box>
                                            <Typography variant="caption" color="text.secondary">Activity</Typography>
                                            <Typography variant="body2" fontWeight={600}>{run.knowledge_steps} knowledge · {run.model_iterations} LLM · {run.tool_calls} tools</Typography>
                                        </Box>
                                    </Box>
                                    <Stack direction="row" spacing={0.75} alignItems="center" sx={{ ml: { lg: "auto" } }}>
                                        <Chip size="small" color={statusColor(run.status)} label={STATUS_LABELS[run.status]} />
                                        {run.parent_run_id && <Button size="small" onClick={() => showParentRun(run)}>Open parent</Button>}
                                        {run.child_run_count > 0 && <Button size="small" onClick={() => showChildRuns(run)}>View children</Button>}
                                        <Tooltip title="Copy Run ID"><IconButton size="small" onClick={() => void navigator.clipboard.writeText(run.run_id)}><ContentCopyOutlinedIcon fontSize="small" /></IconButton></Tooltip>
                                        <Tooltip title={expandedRunId === run.run_id ? "Hide timeline" : "Show timeline"}>
                                            <IconButton size="small" onClick={() => void toggleTimeline(run)}>
                                                {expandedRunId === run.run_id ? <ExpandLessIcon /> : <ExpandMoreIcon />}
                                            </IconButton>
                                        </Tooltip>
                                    </Stack>
                                </Stack>
                                <Typography variant="caption" color="text.secondary" display="block" mt={1} sx={{ overflowWrap: "anywhere" }}>
                                    {run.last_event_at ? new Date(run.last_event_at).toLocaleString() : "Time unavailable"} · Run {run.run_id}
                                    {run.child_run_count ? ` · ${run.child_run_count} child Run${run.child_run_count === 1 ? "" : "s"}` : ""}
                                    {run.failed_tool_calls ? ` · ${run.failed_tool_calls} tool failure${run.failed_tool_calls === 1 ? "" : "s"}` : ""}
                                    {run.error_category ? ` · ${run.error_category.replaceAll("_", " ")}` : ""}
                                    {run.error_type ? ` · ${run.error_type}` : ""}
                                </Typography>
                                {(run.agent_mode || run.route_type || run.provider || run.model) && (
                                    <Typography variant="caption" color="text.secondary" display="block">
                                        {[run.agent_mode, run.route_type?.replaceAll("_", " "), run.provider, run.model].filter(Boolean).join(" · ")}
                                    </Typography>
                                )}
                                {run.usage && (
                                    <Typography variant="caption" color="text.secondary" display="block">
                                        Metering {run.usage.reported_call_count}/{run.usage.model_call_count} model calls · Pricing {run.usage.priced_call_count}/{run.usage.model_call_count} model calls
                                    </Typography>
                                )}
                            </Box>
                            <Collapse in={expandedRunId === run.run_id} unmountOnExit>
                                <Divider />
                                <Box sx={{ p: 1.5, bgcolor: "action.hover" }}>
                                    <Typography fontWeight={700} mb={1}>Run timeline</Typography>
                                    {timelineLoading === run.run_id ? <CircularProgress size={24} /> : (
                                        <Stack spacing={0}>
                                            {(eventsByRun[run.run_id] ?? []).map((event, index, timeline) => (
                                                <Box key={event._id} sx={{ display: "grid", gridTemplateColumns: "20px minmax(0, 1fr)", gap: 1 }}>
                                                    <Stack alignItems="center">
                                                        <Box sx={{ width: 9, height: 9, borderRadius: "50%", bgcolor: event.status === "error" ? "error.main" : event.status === "cancelled" ? "warning.main" : "primary.main", mt: 0.65 }} />
                                                        {index < timeline.length - 1 && <Box sx={{ width: 1, flex: 1, minHeight: 28, bgcolor: "divider" }} />}
                                                    </Stack>
                                                    <Box pb={1.25}>
                                                        <Stack direction={{ xs: "column", sm: "row" }} gap={0.75} alignItems={{ sm: "center" }}>
                                                            <Typography variant="body2" fontWeight={650}>{event.event_type.replaceAll("_", " ")}</Typography>
                                                            {event.tool_name && <Chip size="small" variant="outlined" label={event.tool_name} />}
                                                            <Typography variant="caption" color="text.secondary" sx={{ ml: { sm: "auto" } }}>{new Date(event.created_at).toLocaleString()}</Typography>
                                                        </Stack>
                                                        <Typography variant="caption" color="text.secondary">
                                                            {[event.status, event.source, eventFacts(event)].filter(Boolean).join(" · ")}
                                                        </Typography>
                                                    </Box>
                                                </Box>
                                            ))}
                                            {!eventsByRun[run.run_id]?.length && <Typography variant="body2" color="text.secondary">No timeline events are available.</Typography>}
                                        </Stack>
                                    )}
                                </Box>
                            </Collapse>
                        </Paper>
                    ))}
                    {!runs.length && <Alert severity="info">No Agent Runs matched the selected filters.</Alert>}
                </Stack>
            )}
            <Dialog open={retentionConfirmOpen} onClose={() => !retentionSaving && setRetentionConfirmOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>Change Agent Run log retention?</DialogTitle>
                <DialogContent>
                    <Alert severity={retentionDraft < retentionDays ? "warning" : "info"}>
                        Existing and new Agent Run logs will expire {retentionDraft} days after they were created.
                        {retentionDraft < retentionDays ? " Older logs may be deleted by MongoDB shortly after this change and cannot be recovered." : ""}
                    </Alert>
                </DialogContent>
                <DialogActions>
                    <Button disabled={retentionSaving} onClick={() => setRetentionConfirmOpen(false)}>Cancel</Button>
                    <Button variant="contained" disabled={retentionSaving} onClick={() => void saveRetention()}>
                        {retentionSaving ? "Saving…" : "Confirm change"}
                    </Button>
                </DialogActions>
            </Dialog>
        </Stack>
    );
}
