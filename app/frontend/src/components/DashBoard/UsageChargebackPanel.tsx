import React, { useEffect, useState } from "react";
import {
    Alert, Autocomplete, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
    FormControl, InputLabel, MenuItem, Paper, Select, Stack, TextField, Typography
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DownloadIcon from "@mui/icons-material/Download";
import LockOutlinedIcon from "@mui/icons-material/LockOutlined";
import RefreshIcon from "@mui/icons-material/Refresh";
import { useMsal } from "@azure/msal-react";

import {
    closeUsageChargebackPeriodApi,
    createUsageChargebackFxRateApi,
    exportUsageChargebackPeriodApi,
    getUsageChargebackApi,
    retireUsageChargebackFxRateApi,
    updateUsageChargebackSettingsApi,
    voidUsageChargebackPeriodApi
} from "../../api/api";
import {
    ChargebackResponse, ChargebackSettings, ChargebackTeamRule, MissingPriceMapping
} from "../../api/models";
import { getToken } from "../../authConfig";

const currentMonth = () => {
    const value = new Date();
    return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}`;
};
const today = () => {
    const value = new Date();
    return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
};
const money = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 6 });

const download = (blob: Blob, filename: string) => {
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    URL.revokeObjectURL(url);
};

export const UsageChargebackPanel: React.FC<{
    visible: boolean;
    onCreatePrice: (mapping: MissingPriceMapping) => void;
}> = ({ visible, onCreatePrice }) => {
    const client = useMsal().instance;
    const [month, setMonth] = useState(currentMonth());
    const [data, setData] = useState<ChargebackResponse | null>(null);
    const [draft, setDraft] = useState<ChargebackSettings | null>(null);
    const [loading, setLoading] = useState(false);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");
    const [fxOpen, setFxOpen] = useState(false);
    const [fx, setFx] = useState({ rate: "", effective_from: today(), effective_to: "", source_reference: "" });
    const [closeOpen, setCloseOpen] = useState(false);
    const [closeConfirmation, setCloseConfirmation] = useState("");
    const [voidTarget, setVoidTarget] = useState<{ id: string; month: string } | null>(null);
    const [voidReason, setVoidReason] = useState("");
    const [voidConfirmation, setVoidConfirmation] = useState("");

    const load = async () => {
        setLoading(true); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            const result = await getUsageChargebackApi(token, month);
            setData(result); setDraft(result.settings);
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to load chargeback");
        } finally { setLoading(false); }
    };

    useEffect(() => { if (visible) void load(); }, [visible, month]);

    const saveSettings = async () => {
        if (!draft) return;
        setSaving(true); setError(""); setMessage("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            await updateUsageChargebackSettingsApi({
                timezone: draft.timezone,
                display_currency: draft.display_currency,
                shared_monthly_cost_usd: Number(draft.shared_monthly_cost_usd || 0),
                allocation_method: draft.allocation_method,
                default_markup_percent: Number(draft.default_markup_percent || 0),
                budget_warning_percent: Number(draft.budget_warning_percent || 80),
                team_rules: draft.team_rules
            }, token);
            setMessage("Chargeback settings saved as a new configuration version.");
            await load();
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to save chargeback settings");
        } finally { setSaving(false); }
    };

    const teamRule = (teamId: string): ChargebackTeamRule =>
        draft?.team_rules.find(item => item.team_id === teamId) ?? { team_id: teamId, monthly_budget_usd: null, markup_percent: null };

    const updateTeamRule = (teamId: string, key: "monthly_budget_usd" | "markup_percent", value: number | null) => {
        setDraft(current => {
            if (!current) return current;
            const existing = current.team_rules.find(item => item.team_id === teamId);
            const next = existing
                ? current.team_rules.map(item => item.team_id === teamId ? { ...item, [key]: value } : item)
                : [...current.team_rules, { team_id: teamId, monthly_budget_usd: null, markup_percent: null, [key]: value }];
            return { ...current, team_rules: next.filter(item => item.monthly_budget_usd != null || item.markup_percent != null) };
        });
    };

    const createFx = async () => {
        setSaving(true); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            await createUsageChargebackFxRateApi({
                rate: Number(fx.rate), effective_from: fx.effective_from,
                effective_to: fx.effective_to || null, source_reference: fx.source_reference
            }, token);
            setFxOpen(false); setFx({ rate: "", effective_from: today(), effective_to: "", source_reference: "" });
            await load();
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to add FX rate"); }
        finally { setSaving(false); }
    };

    const retireFx = async (rateId: string) => {
        if (!window.confirm("Retire this FX rate version? Closed periods will retain their snapshot.")) return;
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            await retireUsageChargebackFxRateApi(rateId, token); await load();
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to retire FX rate"); }
    };

    const closePeriod = async () => {
        setSaving(true); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            await closeUsageChargebackPeriodApi(month, closeConfirmation, token);
            setCloseOpen(false); setCloseConfirmation(""); setMessage(`${month} was closed with an immutable snapshot.`);
            await load();
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to close period"); }
        finally { setSaving(false); }
    };

    const voidPeriod = async () => {
        if (!voidTarget) return;
        setSaving(true); setError("");
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            await voidUsageChargebackPeriodApi(voidTarget.id, voidReason, voidConfirmation, token);
            setVoidTarget(null); setVoidReason(""); setVoidConfirmation("");
            setMessage("The closed snapshot was voided. Its audit record and export remain available.");
            await load();
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to void period"); }
        finally { setSaving(false); }
    };

    const exportPeriod = async (periodId: string, periodKey: string, revision: number) => {
        try {
            const token = await getToken(client);
            if (!token) throw new Error("Authentication is required");
            download(await exportUsageChargebackPeriodApi(periodId, token), `chargeback-${periodKey}-r${revision}.xlsx`);
        } catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to export chargeback"); }
    };

    if (!data || !draft) return <Paper variant="outlined" sx={{ p: 4 }}><Typography>{loading ? "Loading chargeback…" : "Chargeback is unavailable."}</Typography>{error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}</Paper>;
    const summary = data.summary;
    const qualityReady = summary.overview.usage_coverage_percent === 100
        && summary.overview.pricing_coverage_percent === 100
        && summary.overview.unpriced_audio_requests === 0;
    const displayAmount = (usd: number, thb?: number | null) =>
        draft.display_currency === "THB" && thb != null
            ? `฿${money.format(thb)}`
            : `$${money.format(usd)}`;

    return <Stack spacing={2.5}>
        {error && <Alert severity="error">{error}</Alert>}
        {message && <Alert severity="success" onClose={() => setMessage("")}>{message}</Alert>}
        <Alert severity="info">Open periods are forecasts. A closed period is an immutable snapshot with its Price Catalog, allocation, markup, FX rate, data-quality evidence, and SHA-256 digest.</Alert>

        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Stack direction={{ xs: "column", md: "row" }} alignItems={{ md: "center" }} justifyContent="space-between" gap={2}>
                <Box><Typography variant="h6" fontWeight={850}>Monthly chargeback</Typography><Typography variant="body2" color="text.secondary">Actual-to-date and month-end forecast.</Typography></Box>
                <Stack direction="row" gap={1}><TextField size="small" type="month" label="Month" value={month} onChange={event => setMonth(event.target.value)} InputLabelProps={{ shrink: true }} /><Button startIcon={<RefreshIcon />} onClick={() => void load()} disabled={loading}>Refresh</Button>{summary.period.is_complete && <Button variant="contained" startIcon={<LockOutlinedIcon />} onClick={() => setCloseOpen(true)}>Close period</Button>}</Stack>
            </Stack>
            <Box display="grid" gridTemplateColumns={{ xs: "1fr 1fr", lg: "repeat(5, 1fr)" }} gap={2} mt={2}>
                {[
                    ["Actual chargeback", displayAmount(summary.overview.chargeback_usd, summary.overview.chargeback_thb)],
                    ["Month-end forecast", displayAmount(summary.overview.forecast_chargeback_usd, summary.overview.forecast_chargeback_thb)],
                    ["Usage coverage", `${summary.overview.usage_coverage_percent}%`],
                    ["Pricing coverage", `${summary.overview.pricing_coverage_percent}%`],
                    ["Period progress", `${summary.period.progress_percent}%`]
                ].map(([label, value]) => <Paper key={label} variant="outlined" sx={{ p: 2 }}><Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="h6" fontWeight={850}>{value}</Typography></Paper>)}
            </Box>
            {draft.display_currency === "THB" && !summary.fx_rate && <Alert severity="warning" sx={{ mt: 2 }}>No effective USD/THB rate covers this period. Values remain in USD and the period cannot be closed in THB mode.</Alert>}
            {summary.overview.repriced_model_calls > 0 && <Alert severity="info" sx={{ mt: 2 }}>
                {summary.overview.repriced_model_calls.toLocaleString()} historical model calls were priced for this open Chargeback using the currently effective Price Catalog. Raw usage remains unchanged; closing the period freezes these calculated values in the Finance snapshot.
            </Alert>}
            {!qualityReady && <Alert severity="warning" sx={{ mt: 2 }}>This period cannot be closed yet: usage and pricing coverage must be 100%, and all successful Audio usage must be priced.</Alert>}
        </Paper>

        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Typography variant="h6" fontWeight={850}>Team allocation and forecast</Typography>
            <Box sx={{ overflowX: "auto", mt: 1 }}>
                <Box sx={{ minWidth: 940 }}>
                    {summary.teams.length === 0 ? <Typography color="text.secondary" py={3}>No Team usage or configured Team budget in this month.</Typography> : summary.teams.map(row => <Box key={row.team_id} display="grid" gridTemplateColumns="minmax(180px,1fr) repeat(7, 115px)" gap={1} alignItems="center" py={1.25} borderBottom="1px solid" borderColor="divider">
                        <Box><Typography fontWeight={750}>{row.team_name}</Typography><Typography variant="caption" color="text.secondary">{row.model_calls} calls · {row.total_tokens.toLocaleString()} tokens</Typography></Box>
                        <Typography textAlign="right">${money.format(row.variable_cost_usd)}</Typography>
                        <Typography textAlign="right">${money.format(row.shared_cost_usd)}</Typography>
                        <Typography textAlign="right">{row.markup_percent}%</Typography>
                        <Typography textAlign="right" fontWeight={750}>{displayAmount(row.chargeback_usd, row.chargeback_thb)}</Typography>
                        <Typography textAlign="right" fontWeight={750}>{displayAmount(row.forecast_chargeback_usd, row.forecast_chargeback_thb)}</Typography>
                        <Typography textAlign="right">{row.budget_usd == null ? "—" : `$${money.format(row.budget_usd)}`}</Typography>
                        <Chip size="small" color={row.forecast_budget_percent != null && row.forecast_budget_percent > 100 ? "error" : row.forecast_budget_percent != null && row.forecast_budget_percent >= 80 ? "warning" : "default"} label={row.forecast_budget_percent == null ? "No budget" : `${row.forecast_budget_percent}% budget`} />
                    </Box>)}
                </Box>
            </Box>
        </Paper>

        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography variant="h6" fontWeight={850}>Pricing gaps</Typography><Typography variant="body2" color="text.secondary">Observed model mappings without a matching effective price during the last 90 days.</Typography></Box><Chip label={`${data.missing_price_mappings.length} mappings`} color={data.missing_price_mappings.length ? "warning" : "success"} /></Stack>
            {data.missing_price_mappings.length === 0 ? <Typography color="text.secondary" mt={2}>No missing model price mappings were found.</Typography> : data.missing_price_mappings.map((row, index) => <Stack key={`${row.provider}-${row.model}-${row.profile_id}-${index}`} direction={{ xs: "column", md: "row" }} alignItems={{ md: "center" }} gap={2} py={1.5} borderBottom="1px solid" borderColor="divider">
                <Box flex={1}><Typography fontWeight={750}>{row.model}</Typography><Typography variant="body2" color="text.secondary">{row.provider} · {row.route_type} · {row.profile_name || row.profile_id || "Any profile"}</Typography></Box>
                <Typography>{row.calls} calls</Typography><Typography>{row.tokens.toLocaleString()} tokens</Typography>
                <Button variant="outlined" onClick={() => onCreatePrice(row)}>Create price version</Button>
            </Stack>)}
        </Paper>

        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography variant="h6" fontWeight={850}>Chargeback policy</Typography><Typography variant="body2" color="text.secondary">Configuration version {draft.version}. Saving creates a new version for future open/closed snapshots.</Typography></Box><Button variant="contained" onClick={() => void saveSettings()} disabled={saving}>Save policy</Button></Stack>
            <Box display="grid" gridTemplateColumns={{ xs: "1fr", md: "repeat(3, 1fr)" }} gap={2} mt={2}>
                <Autocomplete
                    disableClearable
                    options={data.timezone_options.includes(draft.timezone)
                        ? data.timezone_options
                        : [draft.timezone, ...data.timezone_options]}
                    value={draft.timezone}
                    groupBy={option => option.includes("/") ? option.split("/")[0] : "General"}
                    onChange={(_event, value) => setDraft({ ...draft, timezone: value })}
                    renderInput={params => <TextField {...params} label="Time zone" helperText="Used for monthly boundaries, forecasts, and closed periods." />}
                />
                <FormControl><InputLabel>Display currency</InputLabel><Select label="Display currency" value={draft.display_currency} onChange={event => setDraft({ ...draft, display_currency: event.target.value as "USD" | "THB" })}><MenuItem value="USD">USD</MenuItem><MenuItem value="THB">THB</MenuItem></Select></FormControl>
                <TextField type="number" label="Shared monthly cost (USD)" value={draft.shared_monthly_cost_usd} onChange={event => setDraft({ ...draft, shared_monthly_cost_usd: Number(event.target.value) })} inputProps={{ min: 0, step: "any" }} />
                <FormControl><InputLabel>Shared cost allocation</InputLabel><Select label="Shared cost allocation" value={draft.allocation_method} onChange={event => setDraft({ ...draft, allocation_method: event.target.value as ChargebackSettings["allocation_method"] })}><MenuItem value="proportional_estimated_cost">Proportional to estimated cost</MenuItem><MenuItem value="proportional_tokens">Proportional to tokens</MenuItem><MenuItem value="equal_active_teams">Equal active/configured Teams</MenuItem></Select></FormControl>
                <TextField type="number" label="Default markup (%)" value={draft.default_markup_percent} onChange={event => setDraft({ ...draft, default_markup_percent: Number(event.target.value) })} inputProps={{ min: 0, max: 1000, step: "any" }} />
                <TextField type="number" label="Budget warning (%)" value={draft.budget_warning_percent} onChange={event => setDraft({ ...draft, budget_warning_percent: Number(event.target.value) })} inputProps={{ min: 1, max: 100, step: "any" }} />
            </Box>
            <Typography fontWeight={800} mt={2}>Team budgets and markup overrides</Typography>
            <Box display="grid" gridTemplateColumns={{ xs: "1fr", lg: "1fr 1fr" }} gap={1.5} mt={1}>
                {data.teams.map(team => { const rule = teamRule(team._id); return <Paper key={team._id} variant="outlined" sx={{ p: 1.5 }}><Typography fontWeight={700} mb={1}>{team.name}</Typography><Stack direction="row" gap={1}><TextField size="small" type="number" label="Monthly budget USD" value={rule.monthly_budget_usd ?? ""} onChange={event => updateTeamRule(team._id, "monthly_budget_usd", event.target.value === "" ? null : Number(event.target.value))} /><TextField size="small" type="number" label="Markup override %" value={rule.markup_percent ?? ""} onChange={event => updateTeamRule(team._id, "markup_percent", event.target.value === "" ? null : Number(event.target.value))} /></Stack></Paper>; })}
            </Box>
        </Paper>

        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography variant="h6" fontWeight={850}>USD/THB rate versions</Typography><Typography variant="body2" color="text.secondary">Manual, source-referenced rates for reproducible Finance exports.</Typography></Box><Button startIcon={<AddIcon />} onClick={() => setFxOpen(true)}>Add rate</Button></Stack>
            {data.fx_rates.length === 0 ? <Typography color="text.secondary" mt={2}>No FX rate versions. USD reporting remains available.</Typography> : data.fx_rates.map(rate => <Stack key={rate._id} direction="row" gap={2} alignItems="center" py={1.25} borderBottom="1px solid" borderColor="divider"><Typography fontWeight={800}>1 USD = {rate.rate} THB</Typography><Typography variant="body2" color="text.secondary" flex={1}>{rate.source_reference} · {rate.effective_from.slice(0, 10)}{rate.effective_to ? ` to ${rate.effective_to.slice(0, 10)}` : " onward"}</Typography><Chip size="small" label={rate.enabled ? "Active" : "Retired"} color={rate.enabled ? "success" : "default"} />{rate.enabled && <Button color="warning" onClick={() => void retireFx(rate._id)}>Retire</Button>}</Stack>)}
        </Paper>

        <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 3 }}>
            <Typography variant="h6" fontWeight={850}>Closed periods and Finance exports</Typography>
            {data.periods.length === 0 ? <Typography color="text.secondary" mt={2}>No month has been closed yet.</Typography> : data.periods.map(period => <Stack key={period._id} direction={{ xs: "column", md: "row" }} gap={2} alignItems={{ md: "center" }} py={1.5} borderBottom="1px solid" borderColor="divider"><Box flex={1}><Typography fontWeight={800}>{period.period_key} · Revision {period.revision}</Typography><Typography variant="body2" color="text.secondary">{period.snapshot_sha256.slice(0, 16)}… · ${money.format(period.summary.overview.chargeback_usd)}</Typography></Box><Chip label={period.status} color={period.status === "closed" ? "success" : "default"} /><Button startIcon={<DownloadIcon />} onClick={() => void exportPeriod(period._id, period.period_key, period.revision)}>Finance Excel</Button>{period.status === "closed" && <Button color="warning" onClick={() => setVoidTarget({ id: period._id, month: period.period_key })}>Void</Button>}</Stack>)}
        </Paper>

        <Dialog open={fxOpen} onClose={() => !saving && setFxOpen(false)} maxWidth="sm" fullWidth><DialogTitle>Add immutable USD/THB rate</DialogTitle><DialogContent><Stack spacing={2} pt={1}><TextField type="number" label="THB per 1 USD" required value={fx.rate} onChange={event => setFx({ ...fx, rate: event.target.value })} /><TextField type="date" label="Effective from" value={fx.effective_from} onChange={event => setFx({ ...fx, effective_from: event.target.value })} InputLabelProps={{ shrink: true }} /><TextField type="date" label="Effective to (optional)" value={fx.effective_to} onChange={event => setFx({ ...fx, effective_to: event.target.value })} InputLabelProps={{ shrink: true }} /><TextField label="Source reference" required value={fx.source_reference} onChange={event => setFx({ ...fx, source_reference: event.target.value })} helperText="For example: Bank of Thailand reference date or contract rate. Do not enter credentials." /></Stack></DialogContent><DialogActions><Button onClick={() => setFxOpen(false)}>Cancel</Button><Button variant="contained" onClick={() => void createFx()} disabled={saving || !fx.rate || !fx.source_reference}>Create version</Button></DialogActions></Dialog>
        <Dialog open={closeOpen} onClose={() => !saving && setCloseOpen(false)} maxWidth="sm" fullWidth><DialogTitle>Close {month}</DialogTitle><DialogContent><Alert severity="warning" sx={{ mb: 2 }}>Closing freezes the current prices, allocation, markup, FX rate, and data-quality evidence. It does not modify raw usage.</Alert><TextField fullWidth label={`Type CLOSE ${month}`} value={closeConfirmation} onChange={event => setCloseConfirmation(event.target.value)} /></DialogContent><DialogActions><Button onClick={() => setCloseOpen(false)}>Cancel</Button><Button color="warning" variant="contained" onClick={() => void closePeriod()} disabled={saving || closeConfirmation !== `CLOSE ${month}` || !qualityReady}>Close period</Button></DialogActions></Dialog>
        <Dialog open={Boolean(voidTarget)} onClose={() => !saving && setVoidTarget(null)} maxWidth="sm" fullWidth><DialogTitle>Void closed period</DialogTitle><DialogContent><Alert severity="warning" sx={{ mb: 2 }}>The snapshot remains retained for audit. A later close creates a new revision.</Alert><Stack spacing={2}><TextField label="Reason" value={voidReason} onChange={event => setVoidReason(event.target.value)} /><TextField label={`Type VOID ${voidTarget?.month ?? ""}`} value={voidConfirmation} onChange={event => setVoidConfirmation(event.target.value)} /></Stack></DialogContent><DialogActions><Button onClick={() => setVoidTarget(null)}>Cancel</Button><Button color="warning" variant="contained" onClick={() => void voidPeriod()} disabled={saving || voidReason.trim().length < 3 || voidConfirmation !== `VOID ${voidTarget?.month ?? ""}`}>Void snapshot</Button></DialogActions></Dialog>
    </Stack>;
};
