import React, { useEffect, useMemo, useState } from "react";
import {
    Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogActions,
    DialogContent, DialogTitle, FormControl, FormControlLabel, InputLabel,
    ListItemText, MenuItem, Paper, Select, Stack, Switch, Table, TableBody,
    TableCell, TableContainer, TableHead, TableRow, TextField, Typography
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import EditOutlinedIcon from "@mui/icons-material/EditOutlined";
import SendOutlinedIcon from "@mui/icons-material/SendOutlined";
import { useMsal } from "@azure/msal-react";

import {
    deleteUsageAutomationPolicyApi, getUsageAutomationApi,
    getUsageAutomationConfigApi, runUsageAutomationPolicyApi,
    saveUsageAutomationPolicyApi
} from "../../api/api";
import {
    UsageAutomationConfig, UsageAutomationHistory, UsageAutomationPolicy,
    UsageAutomationPolicyPayload
} from "../../api/models";
import { getToken } from "../../authConfig";

const localTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const defaultPolicyName = (frequency: "daily" | "weekly" | "monthly") => `${frequency[0].toUpperCase()}${frequency.slice(1)} usage and cost report`;
const emptyPolicy = (): UsageAutomationPolicyPayload => ({
    name: defaultPolicyName("weekly"), scope: "system", team_id: "",
    frequency: "weekly", timezone: localTimezone, delivery_hour: 8,
    delivery_minute: 0, day_of_week: 0, day_of_month: 1,
    mail_connection_id: "", recipient_user_ids: [], attach_pdf: true,
    attach_xlsx: true, enabled: true,
    alerts: {
        enabled: true, monthly_budget_usd: null, budget_warning_percent: 80,
        usage_coverage_min_percent: 95, pricing_coverage_min_percent: 100,
        minimum_model_calls: 10, cooldown_hours: 24
    }
});

const dateTime = (value: unknown) => value ? new Date(String(value)).toLocaleString() : "—";
const historyValue = (value: unknown) => value === undefined || value === null || value === "" ? "—" : String(value);

export function UsageAutomationPanel({ visible }: { visible: boolean }) {
    const client = useMsal().instance;
    const [config, setConfig] = useState<UsageAutomationConfig | null>(null);
    const [data, setData] = useState<UsageAutomationHistory>({ policies: [], runs: [], alerts: [] });
    const [loading, setLoading] = useState(false);
    const [busyId, setBusyId] = useState("");
    const [error, setError] = useState("");
    const [notice, setNotice] = useState("");
    const [editingId, setEditingId] = useState<string | undefined>();
    const [draft, setDraft] = useState<UsageAutomationPolicyPayload | null>(null);

    const load = async () => {
        setLoading(true); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            const [nextConfig, nextData] = await Promise.all([
                getUsageAutomationConfigApi(token), getUsageAutomationApi(token)
            ]);
            setConfig(nextConfig); setData(nextData);
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to load report automation");
        } finally { setLoading(false); }
    };

    useEffect(() => { if (visible) void load(); }, [visible]);

    const availableUsers = useMemo(() => {
        if (!draft || !config) return [];
        if (draft.scope === "system") return config.users.filter(user => user.can_view_system);
        return config.users.filter(user => user.report_team_ids.includes(draft.team_id));
    }, [config, draft]);
    const availableMail = useMemo(() => {
        if (!draft || !config) return [];
        if (draft.scope === "system") return config.mail_profiles.filter(item => item.owner_scope === "system");
        return config.mail_profiles.filter(item => item.owner_scope === "team" && item.team_id === draft.team_id);
    }, [config, draft]);

    const openEditor = (policy?: UsageAutomationPolicy) => {
        setError(""); setNotice("");
        if (!policy) { setEditingId(undefined); setDraft(emptyPolicy()); return; }
        const { _id, next_report_at: _nextReport, next_alert_at: _nextAlert, last_error_code: _lastError, ...payload } = policy;
        setEditingId(_id); setDraft(payload);
    };

    const update = <K extends keyof UsageAutomationPolicyPayload>(key: K, value: UsageAutomationPolicyPayload[K]) => {
        setDraft(current => current ? { ...current, [key]: value } : current);
    };
    const updateAlert = (key: keyof UsageAutomationPolicyPayload["alerts"], value: unknown) => {
        setDraft(current => current ? { ...current, alerts: { ...current.alerts, [key]: value } } : current);
    };

    const save = async () => {
        if (!draft) return;
        setBusyId("save"); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            await saveUsageAutomationPolicyApi(draft, token, editingId);
            setDraft(null); setNotice("Automation policy saved."); await load();
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to save report automation");
        } finally { setBusyId(""); }
    };

    const run = async (policy: UsageAutomationPolicy) => {
        if (!window.confirm(`Send “${policy.name}” now using its configured mail profile?`)) return;
        setBusyId(policy._id); setError(""); setNotice("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            setNotice(await runUsageAutomationPolicyApi(policy._id, token)); await load();
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to send report"); }
        finally { setBusyId(""); }
    };

    const remove = async (policy: UsageAutomationPolicy) => {
        if (!window.confirm(`Delete automation “${policy.name}”? History is retained for audit.`)) return;
        setBusyId(policy._id); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            await deleteUsageAutomationPolicyApi(policy._id, token); setNotice("Automation policy deleted."); await load();
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to delete report automation"); }
        finally { setBusyId(""); }
    };

    return <Stack spacing={2.5}>
        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" gap={2}>
                <Box>
                    <Typography variant="h6" fontWeight={850}>Automatic reports and alerts</Typography>
                    <Typography color="text.secondary">Email authorized recipients on a schedule and alert when cost or metering coverage crosses a threshold.</Typography>
                </Box>
                <Button variant="contained" startIcon={<AddIcon />} onClick={() => openEditor()}>Add automation</Button>
            </Stack>
        </Paper>
        {error && <Alert severity="error">{error}</Alert>}
        {notice && <Alert severity="success" onClose={() => setNotice("")}>{notice}</Alert>}
        <Alert severity="info">Reports contain usage metadata and estimated cost only. Prompts, responses, transcripts, tool output, and credentials are not included. System reports use a System Mail Profile; Team reports use a shared profile owned by that Team.</Alert>
        {loading ? <Box textAlign="center" p={5}><CircularProgress /></Box> : data.policies.length === 0 ?
            <Paper variant="outlined" sx={{ p: 4, borderRadius: 3, textAlign: "center" }}><Typography fontWeight={700}>No automation policy yet</Typography><Typography color="text.secondary">Add one when you are ready to send scheduled reports or usage alerts.</Typography></Paper> :
            <Stack spacing={1.5}>{data.policies.map(policy => <Paper key={policy._id} variant="outlined" sx={{ p: 2.25, borderRadius: 3 }}>
                <Stack direction={{ xs: "column", lg: "row" }} justifyContent="space-between" gap={2}>
                    <Box minWidth={0}>
                        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                            <Typography fontWeight={850}>{policy.name}</Typography>
                            <Chip size="small" label={policy.enabled ? "Enabled" : "Disabled"} color={policy.enabled ? "success" : "default"} />
                            <Chip size="small" variant="outlined" label={policy.scope === "system" ? "Entire system" : config?.teams.find(item => item._id === policy.team_id)?.name || "Team"} />
                        </Stack>
                        <Typography variant="body2" color="text.secondary" mt={0.75}>
                            {policy.frequency} · {String(policy.delivery_hour).padStart(2, "0")}:{String(policy.delivery_minute).padStart(2, "0")} · {policy.timezone} · Next report {dateTime(policy.next_report_at)}
                        </Typography>
                        {policy.last_error_code && <Typography variant="body2" color="error.main">Last error: {policy.last_error_code}</Typography>}
                    </Box>
                    <Stack direction="row" spacing={1} alignItems="center">
                        <Button startIcon={<SendOutlinedIcon />} onClick={() => void run(policy)} disabled={busyId === policy._id || !policy.enabled}>Run now</Button>
                        <Button startIcon={<EditOutlinedIcon />} onClick={() => openEditor(policy)}>Edit</Button>
                        <Button color="error" startIcon={<DeleteOutlineIcon />} onClick={() => void remove(policy)} disabled={busyId === policy._id}>Delete</Button>
                    </Stack>
                </Stack>
            </Paper>)}</Stack>}

        <Box display="grid" gridTemplateColumns={{ xs: "1fr", xl: "1fr 1fr" }} gap={2}>
            <HistoryTable title="Report delivery history" rows={data.runs} columns={["status", "run_kind", "recipient_count", "error_code", "created_at"]} />
            <HistoryTable title="Alert history" rows={data.alerts} columns={["alert_type", "level", "value", "threshold", "delivery_status", "created_at"]} />
        </Box>

        <Dialog open={Boolean(draft)} onClose={() => busyId !== "save" && setDraft(null)} maxWidth="md" fullWidth>
            <DialogTitle>{editingId ? "Edit report automation" : "Add report automation"}</DialogTitle>
            {draft && <DialogContent dividers><Stack spacing={2.25} pt={0.5}>
                <TextField label="Name" value={draft.name} onChange={event => update("name", event.target.value)} required />
                <Box display="grid" gridTemplateColumns={{ xs: "1fr", md: "1fr 1fr" }} gap={2}>
                    <FormControl><InputLabel>Scope</InputLabel><Select value={draft.scope} label="Scope" onChange={event => { update("scope", event.target.value as "system" | "team"); update("team_id", ""); update("mail_connection_id", ""); update("recipient_user_ids", []); }}><MenuItem value="system">Entire system</MenuItem><MenuItem value="team">One Team</MenuItem></Select></FormControl>
                    {draft.scope === "team" && <FormControl required><InputLabel>Team</InputLabel><Select value={draft.team_id} label="Team" onChange={event => { update("team_id", event.target.value); update("mail_connection_id", ""); update("recipient_user_ids", []); }}>{config?.teams.map(item => <MenuItem key={item._id} value={item._id}>{item.name}</MenuItem>)}</Select></FormControl>}
                    <FormControl><InputLabel>Frequency</InputLabel><Select value={draft.frequency} label="Frequency" onChange={event => { const next = event.target.value as UsageAutomationPolicyPayload["frequency"]; setDraft(current => current ? { ...current, frequency: next, name: current.name === defaultPolicyName(current.frequency) ? defaultPolicyName(next) : current.name } : current); }}><MenuItem value="daily">Daily</MenuItem><MenuItem value="weekly">Weekly</MenuItem><MenuItem value="monthly">Monthly</MenuItem></Select></FormControl>
                    <TextField label="Timezone (IANA)" value={draft.timezone} onChange={event => update("timezone", event.target.value)} helperText="Example: Asia/Bangkok or UTC" />
                    <TextField type="number" label="Delivery hour" value={draft.delivery_hour} inputProps={{ min: 0, max: 23 }} onChange={event => update("delivery_hour", Number(event.target.value))} />
                    <TextField type="number" label="Delivery minute" value={draft.delivery_minute} inputProps={{ min: 0, max: 59 }} onChange={event => update("delivery_minute", Number(event.target.value))} />
                    {draft.frequency === "weekly" && <FormControl><InputLabel>Day</InputLabel><Select value={draft.day_of_week} label="Day" onChange={event => update("day_of_week", Number(event.target.value))}>{["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((label, index) => <MenuItem key={label} value={index}>{label}</MenuItem>)}</Select></FormControl>}
                    {draft.frequency === "monthly" && <TextField type="number" label="Day of month" value={draft.day_of_month} inputProps={{ min: 1, max: 28 }} onChange={event => update("day_of_month", Number(event.target.value))} />}
                </Box>
                {availableMail.length === 0 && <Alert severity="warning">{draft.scope === "system" ? "Create and enable a System Mail Profile under System administration before saving this policy." : "Create and enable a shared Team Mail Profile for the selected Team before saving this policy."}</Alert>}
                <FormControl required><InputLabel>Shared mail profile</InputLabel><Select value={draft.mail_connection_id} label="Shared mail profile" onChange={event => update("mail_connection_id", event.target.value)}>{availableMail.map(item => <MenuItem key={item._id} value={item._id}>{item.name} · {item.email_address} · {item.team_name}</MenuItem>)}</Select></FormControl>
                <FormControl required><InputLabel>Recipients</InputLabel><Select multiple value={draft.recipient_user_ids} label="Recipients" renderValue={selected => `${selected.length} selected`} onChange={event => update("recipient_user_ids", typeof event.target.value === "string" ? event.target.value.split(",") : event.target.value)}>{availableUsers.map(user => <MenuItem key={user._id} value={user._id}><Checkbox checked={draft.recipient_user_ids.includes(user._id)} /><ListItemText primary={user.name} secondary={user.email || "No email"} /></MenuItem>)}</Select></FormControl>
                <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap><FormControlLabel control={<Checkbox checked={draft.attach_pdf} onChange={event => update("attach_pdf", event.target.checked)} />} label="Attach PDF" /><FormControlLabel control={<Checkbox checked={draft.attach_xlsx} onChange={event => update("attach_xlsx", event.target.checked)} />} label="Attach Excel" /></Stack>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}><Stack spacing={2}>
                    <FormControlLabel control={<Switch checked={draft.alerts.enabled} onChange={event => updateAlert("enabled", event.target.checked)} />} label="Cost and data-quality alerts" />
                    {draft.alerts.enabled && <Typography variant="body2" color="text.secondary">Current usage is evaluated shortly after Save; an email may be sent immediately when a threshold is already breached.</Typography>}
                    {draft.alerts.enabled && <Box display="grid" gridTemplateColumns={{ xs: "1fr", md: "1fr 1fr" }} gap={2}>
                        <TextField type="number" label="Monthly budget (USD, optional)" value={draft.alerts.monthly_budget_usd ?? ""} onChange={event => updateAlert("monthly_budget_usd", event.target.value === "" ? null : Number(event.target.value))} />
                        <TextField type="number" label="Budget warning (%)" value={draft.alerts.budget_warning_percent} onChange={event => updateAlert("budget_warning_percent", Number(event.target.value))} />
                        <TextField type="number" label="Minimum usage coverage (%)" value={draft.alerts.usage_coverage_min_percent} onChange={event => updateAlert("usage_coverage_min_percent", Number(event.target.value))} />
                        <TextField type="number" label="Minimum pricing coverage (%)" value={draft.alerts.pricing_coverage_min_percent} onChange={event => updateAlert("pricing_coverage_min_percent", Number(event.target.value))} />
                        <TextField type="number" label="Minimum model calls" value={draft.alerts.minimum_model_calls} onChange={event => updateAlert("minimum_model_calls", Number(event.target.value))} />
                        <TextField type="number" label="Alert cooldown (hours)" value={draft.alerts.cooldown_hours} onChange={event => updateAlert("cooldown_hours", Number(event.target.value))} />
                    </Box>}
                </Stack></Paper>
                <FormControlLabel control={<Switch checked={draft.enabled} onChange={event => update("enabled", event.target.checked)} />} label="Enabled" />
            </Stack></DialogContent>}
            <DialogActions><Button onClick={() => setDraft(null)} disabled={busyId === "save"}>Cancel</Button><Button variant="contained" onClick={() => void save()} disabled={busyId === "save" || !draft?.mail_connection_id || draft.recipient_user_ids.length === 0}>{busyId === "save" ? "Saving…" : "Save"}</Button></DialogActions>
        </Dialog>
    </Stack>;
}

function HistoryTable({ title, rows, columns }: { title: string; rows: Array<Record<string, unknown>>; columns: string[] }) {
    return <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 3 }}>
        <Typography fontWeight={850} sx={{ p: 2 }}>{title}</Typography>
        <Table size="small"><TableHead><TableRow>{columns.map(column => <TableCell key={column}>{column.replaceAll("_", " ")}</TableCell>)}</TableRow></TableHead>
            <TableBody>{rows.slice(0, 10).map((row, index) => <TableRow key={String(row._id || index)}>{columns.map(column => <TableCell key={column}>{column.endsWith("_at") ? dateTime(row[column]) : historyValue(row[column])}</TableCell>)}</TableRow>)}{rows.length === 0 && <TableRow><TableCell colSpan={columns.length} align="center">No history yet.</TableCell></TableRow>}</TableBody>
        </Table>
    </TableContainer>;
}
