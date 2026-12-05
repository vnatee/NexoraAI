import { useCallback, useEffect, useState } from "react";
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Checkbox,
    Chip,
    CircularProgress,
    Divider,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    FormControlLabel,
    MenuItem,
    Stack,
    Switch,
    TextField,
    Typography
} from "@mui/material";
import RefreshIcon from "@mui/icons-material/Refresh";
import StorageOutlinedIcon from "@mui/icons-material/StorageOutlined";
import HubOutlinedIcon from "@mui/icons-material/HubOutlined";
import WorkHistoryOutlinedIcon from "@mui/icons-material/WorkHistoryOutlined";
import MemoryOutlinedIcon from "@mui/icons-material/MemoryOutlined";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import { useMsal } from "@azure/msal-react";

import {
    getOperationalAlertsApi,
    getSystemHealthApi,
    listSystemOperationEventsApi,
    testOperationalAlertsApi,
    updateOperationalAlertsApi,
    updateSystemEventRetentionApi
} from "../../api/api";
import {
    IntegrationKind,
    OperationalAlertPolicy,
    OperationalAlertsResponse,
    SystemHealthSnapshot,
    SystemHealthStatus,
    SystemOperationEvent
} from "../../api/models";
import { getToken } from "../../authConfig";

const KIND_LABELS: Record<IntegrationKind, string> = {
    rest_api: "REST APIs",
    database: "Databases",
    mail: "Mail",
    messaging: "Messaging",
    mcp: "MCP",
    business_documents: "Business documents",
    web_search: "Web Search"
};

const statusColor = (status: SystemHealthStatus | "degraded") => {
    if (["healthy", "running"].includes(status)) return "success" as const;
    if (["degraded", "stopped"].includes(status)) return "warning" as const;
    if (status === "unavailable") return "error" as const;
    return "default" as const;
};

const resourceColor = (status: "healthy" | "warning" | "critical" | "unavailable") => {
    if (status === "healthy") return "success" as const;
    if (status === "warning") return "warning" as const;
    return "error" as const;
};

const formatBytes = (value: number) => {
    if (!Number.isFinite(value) || value <= 0) return "0 B";
    const units = ["B", "KB", "MB", "GB", "TB"];
    const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
    return `${(value / 1024 ** index).toFixed(index >= 3 ? 1 : 0)} ${units[index]}`;
};

const formatUptime = (seconds: number) => {
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    return [days ? `${days}d` : "", hours ? `${hours}h` : "", `${minutes}m`].filter(Boolean).join(" ");
};

const eventColor = (severity: SystemOperationEvent["severity"]) => {
    if (severity === "ERROR" || severity === "CRITICAL") return "error" as const;
    if (severity === "WARNING") return "warning" as const;
    return "info" as const;
};

const ALERT_CATEGORY_LABELS: Record<keyof OperationalAlertPolicy["categories"], string> = {
    service_health: "Service health",
    application_errors: "Application errors",
    resource_pressure: "Resource pressure",
    background_jobs: "Background jobs"
};

const copyOperationalPolicy = (policy: OperationalAlertPolicy): OperationalAlertPolicy => ({
    ...policy,
    recipient_user_ids: [...policy.recipient_user_ids],
    categories: { ...policy.categories }
});

function Metric({ label, value, tone = "default" }: { label: string; value: number; tone?: "default" | "warning" | "error" }) {
    return (
        <Card variant="outlined" sx={{ minWidth: 150, borderColor: tone === "error" ? "error.light" : tone === "warning" ? "warning.light" : "divider" }}>
            <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                <Typography variant="h5" fontWeight={700}>{value}</Typography>
                <Typography variant="body2" color="text.secondary">{label}</Typography>
            </CardContent>
        </Card>
    );
}

export function SystemHealthManagement() {
    const { instance } = useMsal();
    const [snapshot, setSnapshot] = useState<SystemHealthSnapshot | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");
    const [events, setEvents] = useState<SystemOperationEvent[]>([]);
    const [eventLoading, setEventLoading] = useState(false);
    const [eventSeverity, setEventSeverity] = useState("");
    const [eventService, setEventService] = useState("");
    const [eventHours, setEventHours] = useState(24);
    const [retentionDays, setRetentionDays] = useState(30);
    const [retentionDraft, setRetentionDraft] = useState(30);
    const [retentionSaving, setRetentionSaving] = useState(false);
    const [retentionConfirmOpen, setRetentionConfirmOpen] = useState(false);
    const [operationalAlerts, setOperationalAlerts] = useState<OperationalAlertsResponse | null>(null);
    const [alertDraft, setAlertDraft] = useState<OperationalAlertPolicy | null>(null);
    const [alertDialogOpen, setAlertDialogOpen] = useState(false);
    const [alertSaving, setAlertSaving] = useState(false);
    const [alertTesting, setAlertTesting] = useState(false);

    const loadEvents = useCallback(async (overrides: { severity?: string; service?: string; hours?: number } = {}) => {
        setEventLoading(true);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const response = await listSystemOperationEventsApi({
                severity: overrides.severity ?? eventSeverity,
                service: overrides.service ?? eventService,
                hours: overrides.hours ?? eventHours,
                limit: 200
            }, token);
            setEvents(response.events);
            setRetentionDays(response.retention_days);
            setRetentionDraft(response.retention_days);
        } catch (value) {
            setError(value instanceof Error ? value.message : "Unable to load system events");
        } finally {
            setEventLoading(false);
        }
    }, [eventHours, eventService, eventSeverity, instance]);

    const load = useCallback(async (showSpinner = true) => {
        if (showSpinner) setLoading(true);
        setError("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const [health, alertSettings] = await Promise.all([
                getSystemHealthApi(token),
                getOperationalAlertsApi(token)
            ]);
            setSnapshot(health);
            setOperationalAlerts(alertSettings);
            setAlertDraft(copyOperationalPolicy(alertSettings.policy));
            await loadEvents();
        } catch (value) {
            setError(value instanceof Error ? value.message : "Unable to load system health");
        } finally {
            if (showSpinner) setLoading(false);
        }
    }, [instance, loadEvents]);

    useEffect(() => {
        void load();
    }, [instance]);

    const saveRetention = async () => {
        setRetentionSaving(true);
        setError("");
        setMessage("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const days = await updateSystemEventRetentionApi(retentionDraft, token);
            setRetentionDays(days);
            setRetentionDraft(days);
            if (eventHours > days * 24) setEventHours(days * 24);
            setMessage(`System events will be retained for ${days} days.`);
            setRetentionConfirmOpen(false);
        } catch (value) {
            setError(value instanceof Error ? value.message : "Unable to update system event retention");
        } finally {
            setRetentionSaving(false);
        }
    };

    const saveOperationalAlerts = async () => {
        if (!alertDraft) return;
        setAlertSaving(true);
        setError("");
        setMessage("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const policy = await updateOperationalAlertsApi(alertDraft, token);
            setOperationalAlerts(current => current ? { ...current, policy } : current);
            setAlertDraft(copyOperationalPolicy(policy));
            setAlertDialogOpen(false);
            setMessage(policy.enabled ? "Operational alerts are enabled." : "Operational alert settings were saved. Alerts are disabled.");
        } catch (value) {
            setError(value instanceof Error ? value.message : "Unable to save operational alert settings");
        } finally {
            setAlertSaving(false);
        }
    };

    const testOperationalAlerts = async () => {
        setAlertTesting(true);
        setError("");
        setMessage("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("No authentication token");
            const recipientCount = await testOperationalAlertsApi(token);
            setMessage(`Operational alert test sent to ${recipientCount} System Admin${recipientCount === 1 ? "" : "s"}.`);
            const settings = await getOperationalAlertsApi(token);
            setOperationalAlerts(settings);
        } catch (value) {
            setError(value instanceof Error ? value.message : "Unable to send operational alert test");
        } finally {
            setAlertTesting(false);
        }
    };

    return (
        <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ xs: "flex-start", sm: "center" }} gap={1}>
                <Box>
                    <Typography variant="h6">System operations</Typography>
                    <Typography variant="body2" color="text.secondary">
                        Health, runtime capacity and metadata-only operational events. Raw logs, prompts, tool output and credentials are not collected here.
                    </Typography>
                </Box>
                <Button startIcon={<RefreshIcon />} variant="outlined" onClick={() => void load()} disabled={loading} sx={{ width: { xs: "100%", sm: 148 }, height: 40 }}>Refresh</Button>
            </Stack>

            {error && <Alert severity="error">{error}</Alert>}
            {message && <Alert severity="success" onClose={() => setMessage("")}>{message}</Alert>}
            {loading && !snapshot ? (
                <Box textAlign="center" py={6}><CircularProgress /></Box>
            ) : snapshot && (
                <>
                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems={{ xs: "stretch", sm: "center" }}>
                        <Chip color={statusColor(snapshot.status)} label={`Overall · ${snapshot.status}`} sx={{ alignSelf: { xs: "flex-start", sm: "center" }, textTransform: "capitalize" }} />
                        <Typography variant="caption" color="text.secondary">
                            Last checked {new Date(snapshot.checked_at).toLocaleString()}
                        </Typography>
                    </Stack>

                    <Card variant="outlined">
                        <CardContent>
                            <Stack direction="row" spacing={1} alignItems="center" mb={2}>
                                <InfoOutlinedIcon color="primary" />
                                <Typography fontWeight={700}>Application instance</Typography>
                            </Stack>
                            <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 1.5 }}>
                                <OperationValue label="Environment" value={snapshot.deployment.environment} />
                                <OperationValue label="Version" value={snapshot.deployment.version || "Not provided"} />
                                <OperationValue label="Process uptime" value={formatUptime(snapshot.deployment.uptime_seconds)} />
                                <OperationValue label="Process started" value={new Date(snapshot.deployment.process_started_at).toLocaleString()} />
                                <OperationValue label="Restart count" value={snapshot.deployment.restart_count ?? "Unavailable"} detail={snapshot.deployment.restart_count_note} />
                            </Box>
                        </CardContent>
                    </Card>

                    {operationalAlerts && (
                        <Card variant="outlined">
                            <CardContent>
                                <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" alignItems={{ xs: "stretch", md: "center" }} gap={2}>
                                    <Box sx={{ minWidth: 0 }}>
                                        <Stack direction="row" spacing={1} alignItems="center" mb={0.5}>
                                            <Typography fontWeight={700}>Operational alerts</Typography>
                                            <Chip
                                                size="small"
                                                color={operationalAlerts.policy.enabled ? "success" : "default"}
                                                label={operationalAlerts.policy.enabled ? "Enabled" : "Disabled"}
                                            />
                                        </Stack>
                                        <Typography variant="body2" color="text.secondary">
                                            Metadata-only email alerts to selected System Admins through a System Mail Profile.
                                        </Typography>
                                        <Typography variant="caption" color="text.secondary" display="block" mt={0.75}>
                                            {operationalAlerts.policy.mail_connection_id
                                                ? operationalAlerts.mail_profiles.find(item => item._id === operationalAlerts.policy.mail_connection_id)?.name ?? "Unavailable mail profile"
                                                : "No mail profile selected"}
                                            {` · ${operationalAlerts.policy.recipient_user_ids.length} recipient${operationalAlerts.policy.recipient_user_ids.length === 1 ? "" : "s"}`}
                                            {` · ${operationalAlerts.policy.cooldown_minutes} minute cooldown`}
                                        </Typography>
                                        {operationalAlerts.history[0] && (
                                            <Typography variant="caption" color="text.secondary" display="block">
                                                Last delivery: {operationalAlerts.history[0].status} · {new Date(operationalAlerts.history[0].created_at).toLocaleString()}
                                            </Typography>
                                        )}
                                    </Box>
                                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ flexShrink: 0 }}>
                                        <Button
                                            variant="outlined"
                                            disabled={alertTesting || !operationalAlerts.policy.mail_connection_id || !operationalAlerts.policy.recipient_user_ids.length}
                                            onClick={() => void testOperationalAlerts()}
                                            sx={{ width: { xs: "100%", sm: 148 }, height: 40, whiteSpace: "nowrap" }}
                                        >
                                            {alertTesting ? "Sending…" : "Send test"}
                                        </Button>
                                        <Button
                                            variant="contained"
                                            onClick={() => {
                                                setAlertDraft(copyOperationalPolicy(operationalAlerts.policy));
                                                setAlertDialogOpen(true);
                                            }}
                                            sx={{ width: { xs: "100%", sm: 148 }, height: 40 }}
                                        >
                                            Configure
                                        </Button>
                                    </Stack>
                                </Stack>
                            </CardContent>
                        </Card>
                    )}

                    <Card variant="outlined">
                        <CardContent>
                            <Stack direction="row" spacing={1} alignItems="center" mb={0.5}>
                                <MemoryOutlinedIcon color="primary" />
                                <Typography fontWeight={700}>Runtime resources</Typography>
                                <Chip size="small" color={resourceColor(snapshot.resources.status)} label={snapshot.resources.status} sx={{ ml: "auto", textTransform: "capitalize" }} />
                            </Stack>
                            <Typography variant="caption" color="text.secondary" display="block" mb={2}>
                                {snapshot.resources.scope_label}. Container deployments may differ from physical host capacity.
                            </Typography>
                            {snapshot.resources.cpu && snapshot.resources.memory && snapshot.resources.disk ? (
                                <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 1.5 }}>
                                    <ResourceMetric
                                        label="CPU"
                                        percent={snapshot.resources.cpu.usage_percent}
                                        detail={`${snapshot.resources.cpu.logical_cores} logical cores${snapshot.resources.cpu.load_average_1m === null ? "" : ` · Load ${snapshot.resources.cpu.load_average_1m}`}`}
                                    />
                                    <ResourceMetric
                                        label="Memory"
                                        percent={snapshot.resources.memory.usage_percent}
                                        detail={`${formatBytes(snapshot.resources.memory.used_bytes)} / ${formatBytes(snapshot.resources.memory.total_bytes)}`}
                                    />
                                    <ResourceMetric
                                        label="Disk /"
                                        percent={snapshot.resources.disk.usage_percent}
                                        detail={`${formatBytes(snapshot.resources.disk.used_bytes)} / ${formatBytes(snapshot.resources.disk.total_bytes)}`}
                                    />
                                    <Card variant="outlined">
                                        <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                                            <Typography variant="h5" fontWeight={700}>{formatBytes(snapshot.resources.process?.resident_memory_bytes ?? 0)}</Typography>
                                            <Typography variant="body2" color="text.secondary">Application memory</Typography>
                                        </CardContent>
                                    </Card>
                                </Box>
                            ) : (
                                <Alert severity="warning">Runtime resource metrics are unavailable.</Alert>
                            )}
                        </CardContent>
                    </Card>

                    <Card variant="outlined">
                        <CardContent>
                            <Stack direction="row" spacing={1} alignItems="center" mb={2}>
                                <StorageOutlinedIcon color="primary" />
                                <Typography fontWeight={700}>Core services</Typography>
                            </Stack>
                            <Stack divider={<Divider flexItem />}>
                                {snapshot.services.map(service => (
                                    <Stack key={service.id} direction={{ xs: "column", md: "row" }} gap={1} py={1.25} alignItems={{ md: "center" }}>
                                        <Box flex={1}>
                                            <Typography fontWeight={600}>{service.name}</Typography>
                                            <Typography variant="body2" color="text.secondary">
                                                {[service.provider, service.detail].filter(Boolean).join(" · ")}
                                            </Typography>
                                        </Box>
                                        {service.latency_ms !== undefined && <Typography variant="body2" color="text.secondary">{service.latency_ms} ms</Typography>}
                                        <Chip size="small" color={statusColor(service.status)} label={service.status.replace("_", " ")} sx={{ textTransform: "capitalize" }} />
                                    </Stack>
                                ))}
                            </Stack>
                        </CardContent>
                    </Card>

                    <Card variant="outlined">
                        <CardContent>
                            <Stack direction="row" spacing={1} alignItems="center" mb={2}>
                                <HubOutlinedIcon color="primary" />
                                <Typography fontWeight={700}>Integration health</Typography>
                            </Stack>
                            <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 1.5, mb: 2 }}>
                                <Metric label="Configured" value={snapshot.integrations.total} />
                                <Metric label="Enabled" value={snapshot.integrations.enabled} />
                                <Metric label="Disabled" value={snapshot.integrations.disabled} />
                                <Metric label="Needs attention" value={snapshot.integrations.attention} tone={snapshot.integrations.attention ? "warning" : "default"} />
                            </Box>
                            <Stack direction="row" gap={1} flexWrap="wrap">
                                {snapshot.integrations.by_kind.filter(item => item.total > 0).map(item => (
                                    <Chip key={item.kind} variant="outlined" label={`${KIND_LABELS[item.kind]} · ${item.total}`} color={item.attention ? "warning" : "default"} />
                                ))}
                                {!snapshot.integrations.total && <Typography variant="body2" color="text.secondary">No integrations configured.</Typography>}
                            </Stack>
                        </CardContent>
                    </Card>

                    <Card variant="outlined">
                        <CardContent>
                            <Stack direction="row" spacing={1} alignItems="center" mb={2}>
                                <WorkHistoryOutlinedIcon color="primary" />
                                <Typography fontWeight={700}>Background jobs</Typography>
                            </Stack>
                            <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 2 }}>
                                <JobGroup title="Document ingestion" values={snapshot.jobs.ingestion} />
                                <JobGroup title="Chat attachments" values={snapshot.jobs.attachments} />
                                <JobGroup title="Agent API invocations" values={snapshot.jobs.agent_invocations} />
                            </Box>
                        </CardContent>
                    </Card>

                    <Card variant="outlined">
                        <CardContent>
                            <Stack direction={{ xs: "column", lg: "row" }} justifyContent="space-between" alignItems={{ xs: "stretch", lg: "center" }} gap={2} mb={2}>
                                <Box>
                                    <Typography fontWeight={700}>Recent system events</Typography>
                                    <Typography variant="body2" color="text.secondary">
                                        Error and service-status metadata retained for {retentionDays} days. Message bodies and stack traces are excluded.
                                    </Typography>
                                </Box>
                                <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems="stretch" sx={{ flexShrink: 0 }}>
                                    <TextField
                                        select
                                        size="small"
                                        label="Severity"
                                        value={eventSeverity}
                                        InputLabelProps={{ shrink: true }}
                                        SelectProps={{
                                            displayEmpty: true,
                                            renderValue: selected => {
                                                const value = String(selected ?? "");
                                                if (!value) return "All severity";
                                                return value.charAt(0) + value.slice(1).toLowerCase();
                                            }
                                        }}
                                        onChange={event => {
                                            setEventSeverity(event.target.value);
                                            void loadEvents({ severity: event.target.value });
                                        }}
                                        sx={{ width: { xs: "100%", sm: 148 }, "& .MuiInputBase-root": { height: 40 } }}
                                    >
                                        <MenuItem value="">All severity</MenuItem>
                                        <MenuItem value="ERROR">Error</MenuItem>
                                        <MenuItem value="CRITICAL">Critical</MenuItem>
                                        <MenuItem value="WARNING">Warning</MenuItem>
                                        <MenuItem value="INFO">Info</MenuItem>
                                    </TextField>
                                    <TextField
                                        select
                                        size="small"
                                        label="Time window"
                                        value={eventHours}
                                        onChange={event => {
                                            const value = Number(event.target.value);
                                            setEventHours(value);
                                            void loadEvents({ hours: value });
                                        }}
                                        sx={{ width: { xs: "100%", sm: 168 }, "& .MuiInputBase-root": { height: 40 } }}
                                    >
                                        <MenuItem value={1}>Last hour</MenuItem>
                                        <MenuItem value={24}>Last 24 hours</MenuItem>
                                        <MenuItem value={168}>Last 7 days</MenuItem>
                                        <MenuItem value={720}>Last 30 days</MenuItem>
                                        {retentionDays > 30 && <MenuItem value={retentionDays * 24}>Retention period</MenuItem>}
                                    </TextField>
                                    <TextField
                                        select
                                        size="small"
                                        label="Service"
                                        value={eventService}
                                        InputLabelProps={{ shrink: true }}
                                        SelectProps={{
                                            displayEmpty: true,
                                            renderValue: selected => {
                                                const value = String(selected ?? "");
                                                if (!value) return "All services";
                                                if (value === snapshot.deployment.service_name) return snapshot.deployment.service_name;
                                                return snapshot.services.find(service => service.id === value)?.name ?? value;
                                            }
                                        }}
                                        onChange={event => {
                                            setEventService(event.target.value);
                                            void loadEvents({ service: event.target.value });
                                        }}
                                        sx={{ width: { xs: "100%", sm: 148 }, "& .MuiInputBase-root": { height: 40 } }}
                                    >
                                        <MenuItem value="">All services</MenuItem>
                                        <MenuItem value={snapshot.deployment.service_name}>{snapshot.deployment.service_name}</MenuItem>
                                        {snapshot.services
                                            .filter(service => service.id !== snapshot.deployment.service_name)
                                            .map(service => <MenuItem key={service.id} value={service.id}>{service.name}</MenuItem>)}
                                    </TextField>
                                    <TextField
                                        select
                                        size="small"
                                        label="Log retention"
                                        value={retentionDraft}
                                        onChange={event => setRetentionDraft(Number(event.target.value))}
                                        sx={{ width: { xs: "100%", sm: 148 }, "& .MuiInputBase-root": { height: 40 } }}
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
                                </Stack>
                            </Stack>
                            {eventLoading ? <Box textAlign="center" py={3}><CircularProgress size={28} /></Box> : <Stack divider={<Divider flexItem />}>
                                {events.map(event => (
                                    <Stack key={event._id} direction={{ xs: "column", md: "row" }} gap={1} py={1.25} alignItems={{ md: "center" }}>
                                        <Chip size="small" color={eventColor(event.severity)} label={event.severity} sx={{ alignSelf: { xs: "flex-start", md: "center" }, minWidth: 82 }} />
                                        <Box sx={{ minWidth: 0, flex: 1 }}>
                                            <Typography variant="body2" fontWeight={650}>
                                                {event.event_type === "service_status_changed" ? `${event.service} status changed` : `${event.category.replaceAll("_", " ")} error`}
                                            </Typography>
                                            <Typography variant="caption" color="text.secondary" display="block" sx={{ overflowWrap: "anywhere" }}>
                                                {[
                                                    event.exception_type,
                                                    event.logger,
                                                    event.status ? `${event.previous_status || "initial"} → ${event.status}` : "",
                                                    event.trace_id ? `Trace ${event.trace_id}` : ""
                                                ].filter(Boolean).join(" · ") || "Metadata only"}
                                            </Typography>
                                        </Box>
                                        <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: "nowrap" }}>
                                            {new Date(event.created_at).toLocaleString()}
                                        </Typography>
                                    </Stack>
                                ))}
                                {!events.length && <Alert severity="info">No system events matched the selected filters.</Alert>}
                            </Stack>}
                        </CardContent>
                    </Card>
                </>
            )}
            <Dialog open={alertDialogOpen} onClose={() => !alertSaving && setAlertDialogOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>Operational alerts</DialogTitle>
                <DialogContent>
                    {alertDraft && operationalAlerts && (
                        <Stack spacing={2} sx={{ pt: 1 }}>
                            <Alert severity="info">
                                Alerts contain operational metadata only and can be sent only to active System Admins.
                            </Alert>
                            <FormControlLabel
                                control={
                                    <Switch
                                        checked={alertDraft.enabled}
                                        onChange={event => setAlertDraft(current => current ? { ...current, enabled: event.target.checked } : current)}
                                    />
                                }
                                label="Enable operational alerts"
                            />
                            <TextField
                                select
                                fullWidth
                                label="System Mail Profile"
                                value={alertDraft.mail_connection_id}
                                InputLabelProps={{ shrink: true }}
                                SelectProps={{ displayEmpty: true }}
                                onChange={event => setAlertDraft(current => current ? { ...current, mail_connection_id: event.target.value } : current)}
                                helperText={!operationalAlerts.mail_profiles.length ? "Create and enable a System Mail Profile first." : "Used only for platform notifications."}
                            >
                                <MenuItem value=""><em>Select a System Mail Profile</em></MenuItem>
                                {operationalAlerts.mail_profiles.map(profile => (
                                    <MenuItem key={profile._id} value={profile._id}>
                                        {profile.name}{profile.email_address ? ` · ${profile.email_address}` : ""}
                                    </MenuItem>
                                ))}
                            </TextField>
                            <TextField
                                select
                                fullWidth
                                label="System Admin recipients"
                                value={alertDraft.recipient_user_ids}
                                InputLabelProps={{ shrink: true }}
                                SelectProps={{
                                    multiple: true,
                                    displayEmpty: true,
                                    renderValue: selected => {
                                        const ids = Array.isArray(selected) ? selected.map(String) : [];
                                        if (!ids.length) return "Select System Admins";
                                        return operationalAlerts.recipients
                                            .filter(item => ids.includes(item._id))
                                            .map(item => item.name)
                                            .join(", ");
                                    }
                                }}
                                onChange={event => {
                                    const value = event.target.value;
                                    const ids = Array.isArray(value) ? value.map(String) : String(value).split(",").filter(Boolean);
                                    setAlertDraft(current => current ? { ...current, recipient_user_ids: ids } : current);
                                }}
                                helperText="Only active System Admin accounts with a valid email address are available."
                            >
                                {operationalAlerts.recipients.map(recipient => (
                                    <MenuItem key={recipient._id} value={recipient._id}>
                                        <Checkbox checked={alertDraft.recipient_user_ids.includes(recipient._id)} />
                                        <Box>
                                            <Typography variant="body2">{recipient.name}</Typography>
                                            <Typography variant="caption" color="text.secondary">{recipient.email}</Typography>
                                        </Box>
                                    </MenuItem>
                                ))}
                            </TextField>
                            <Box>
                                <Typography variant="body2" fontWeight={650} mb={0.5}>Alert categories</Typography>
                                <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" } }}>
                                    {(Object.keys(ALERT_CATEGORY_LABELS) as Array<keyof OperationalAlertPolicy["categories"]>).map(key => (
                                        <FormControlLabel
                                            key={key}
                                            control={
                                                <Checkbox
                                                    checked={alertDraft.categories[key]}
                                                    onChange={event => setAlertDraft(current => current ? {
                                                        ...current,
                                                        categories: { ...current.categories, [key]: event.target.checked }
                                                    } : current)}
                                                />
                                            }
                                            label={ALERT_CATEGORY_LABELS[key]}
                                        />
                                    ))}
                                </Box>
                            </Box>
                            <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 1.5 }}>
                                <TextField
                                    type="number"
                                    label="Application error threshold"
                                    value={alertDraft.application_error_threshold}
                                    inputProps={{ min: 1, max: 10000 }}
                                    onChange={event => setAlertDraft(current => current ? { ...current, application_error_threshold: Number(event.target.value) } : current)}
                                />
                                <TextField
                                    select
                                    label="Error window"
                                    value={alertDraft.window_minutes}
                                    onChange={event => setAlertDraft(current => current ? { ...current, window_minutes: Number(event.target.value) as 5 | 15 | 30 } : current)}
                                >
                                    {[5, 15, 30].map(value => <MenuItem key={value} value={value}>{value} minutes</MenuItem>)}
                                </TextField>
                            </Box>
                            <TextField
                                select
                                fullWidth
                                label="Repeat notification cooldown"
                                value={alertDraft.cooldown_minutes}
                                onChange={event => setAlertDraft(current => current ? {
                                    ...current,
                                    cooldown_minutes: Number(event.target.value) as OperationalAlertPolicy["cooldown_minutes"]
                                } : current)}
                                helperText="A recovery notification is sent once the condition clears."
                            >
                                {[15, 30, 60, 180, 360, 720, 1440].map(value => (
                                    <MenuItem key={value} value={value}>{value < 60 ? `${value} minutes` : `${value / 60} hour${value === 60 ? "" : "s"}`}</MenuItem>
                                ))}
                            </TextField>
                        </Stack>
                    )}
                </DialogContent>
                <DialogActions>
                    <Button disabled={alertSaving} onClick={() => setAlertDialogOpen(false)}>Cancel</Button>
                    <Button variant="contained" disabled={alertSaving || !alertDraft} onClick={() => void saveOperationalAlerts()}>
                        {alertSaving ? "Saving…" : "Save"}
                    </Button>
                </DialogActions>
            </Dialog>
            <Dialog open={retentionConfirmOpen} onClose={() => !retentionSaving && setRetentionConfirmOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>Change system event retention?</DialogTitle>
                <DialogContent>
                    <Alert severity={retentionDraft < retentionDays ? "warning" : "info"}>
                        Existing and new system event metadata will expire {retentionDraft} days after it was created.
                        {retentionDraft < retentionDays ? " Older events may be deleted shortly after this change and cannot be recovered." : ""}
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

function OperationValue({ label, value, detail }: { label: string; value: string | number; detail?: string }) {
    return (
        <Box>
            <Typography variant="caption" color="text.secondary">{label}</Typography>
            <Typography variant="body2" fontWeight={650}>{value}</Typography>
            {detail && <Typography variant="caption" color="text.secondary">{detail}</Typography>}
        </Box>
    );
}

function ResourceMetric({ label, percent, detail }: { label: string; percent: number; detail: string }) {
    const tone = percent >= 90 ? "error" : percent >= 80 ? "warning" : "success";
    return (
        <Card variant="outlined">
            <CardContent sx={{ py: 1.5, "&:last-child": { pb: 1.5 } }}>
                <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Typography variant="h5" fontWeight={700}>{percent.toFixed(1)}%</Typography>
                    <Chip size="small" color={tone} label={percent >= 90 ? "Critical" : percent >= 80 ? "Warning" : "Healthy"} />
                </Stack>
                <Typography variant="body2" fontWeight={600}>{label}</Typography>
                <Typography variant="caption" color="text.secondary">{detail}</Typography>
            </CardContent>
        </Card>
    );
}

function JobGroup({ title, values }: { title: string; values: { queued: number; processing: number; failed: number; worker_status: SystemHealthStatus; cleanup_status?: SystemHealthStatus } }) {
    return (
        <Box>
            <Stack direction="row" justifyContent="space-between" alignItems="center" mb={1}>
                <Typography fontWeight={650}>{title}</Typography>
                <Chip size="small" color={statusColor(values.worker_status)} label={`Worker · ${values.worker_status.replace("_", " ")}`} sx={{ textTransform: "capitalize" }} />
            </Stack>
            <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                <Metric label="Queued" value={values.queued} />
                <Metric label="Processing" value={values.processing} />
                <Metric label="Failed" value={values.failed} tone={values.failed ? "error" : "default"} />
            </Stack>
            {values.cleanup_status && (
                <Typography variant="caption" color="text.secondary" display="block" mt={1}>
                    Cleanup worker: {values.cleanup_status.replace("_", " ")}
                </Typography>
            )}
        </Box>
    );
}
