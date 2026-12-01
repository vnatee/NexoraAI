import { useEffect, useRef, useState } from "react";
import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/Delete";
import EditIcon from "@mui/icons-material/Edit";
import GraphicEqIcon from "@mui/icons-material/GraphicEq";
import ScienceIcon from "@mui/icons-material/Science";
import {
    Alert,
    Avatar,
    Box,
    Button,
    Chip,
    CircularProgress,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    FormControlLabel,
    IconButton,
    MenuItem,
    Paper,
    Stack,
    Switch,
    TextField,
    Tooltip,
    Typography
} from "@mui/material";
import { useMsal } from "@azure/msal-react";

import { delete_audio_profile, get_audio_profiles, get_audio_routing, save_audio_profile, save_audio_routing, test_audio_profile } from "../../../api/api";
import { getToken } from "../../../authConfig";
import { useNotification } from "../../../utill/NotificationProvider";

interface AudioProfile {
    _id: string;
    name: string;
    provider_type: "openai_compatible";
    api_style: "openai_v1" | "azure_deployment";
    azure_api_version?: string;
    route_type: "direct" | "enterprise_gateway";
    gateway_adapter: "generic_openai" | "mulesoft" | "litellm";
    auth_type: "none" | "bearer" | "api_key_header" | "client_credentials_headers";
    credential_id?: string;
    api_key_header?: string;
    client_id_header?: string;
    client_secret_header?: string;
    base_url: string;
    transcription_path: string;
    speech_path: string;
    transcription_model: string;
    max_transcription_seconds?: number;
    transcription_timeout_seconds?: number;
    speech_model: string;
    voice: string;
    supports_input: boolean;
    supports_output: boolean;
    enabled: boolean;
    is_default: boolean;
    has_api_key: boolean;
    policy_allowed: boolean;
    transcription_price_per_minute_usd?: number | null;
    speech_price_per_1m_characters_usd?: number | null;
}

export function AudioProfilesPage() {
    const client = useMsal().instance;
    const { showNotification } = useNotification();
    const [profiles, setProfiles] = useState<AudioProfile[]>([]);
    const [routingMode, setRoutingMode] = useState("allow_direct");
    const [editing, setEditing] = useState<AudioProfile | null>(null);
    const [dialogOpen, setDialogOpen] = useState(false);
    const [testProfile, setTestProfile] = useState<AudioProfile | null>(null);
    const load = async (token?: string) => {
        const resolved = token ?? await getToken(client);
        if (resolved) {
            const [nextProfiles, routing] = await Promise.all([get_audio_profiles(resolved), get_audio_routing(resolved)]);
            setProfiles(nextProfiles);
            setRoutingMode(routing.mode || "allow_direct");
        }
    };
    useEffect(() => { load().catch(error => showNotification(error.message, "error")); }, []);

    return <Box sx={{ p: { xs: 2, sm: 3 }, height: "100%", overflowY: "auto" }}>
        <Typography variant="h6">Audio profiles</Typography>
        <Typography variant="body2" color="text.secondary">System-wide speech-to-text and text-to-speech services used by Chat and Agent Playground.</Typography>
        <Alert severity="info" sx={{ my: 2 }}>OpenAI-compatible speech endpoints work with external gateways and local speech servers. API keys are encrypted. Audio and transcripts are not stored in Usage Analytics.</Alert>
        <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
            <Typography fontWeight={700}>System routing policy</Typography>
            <Typography variant="body2" color="text.secondary" mb={1}>Applied by the server to Chat, Playground, and API calls. There is no automatic fallback from private models to cloud models.</Typography>
            <TextField select size="small" label="Allowed route" value={routingMode} sx={{ minWidth: 280 }} onChange={async event => {
                const previous = routingMode;
                const next = event.target.value;
                setRoutingMode(next);
                try {
                    const token = await getToken(client);
                    if (!token) return;
                    await save_audio_routing(next, token);
                    await load(token);
                    showNotification("Audio routing policy saved", "success");
                } catch (error) {
                    setRoutingMode(previous);
                    showNotification(error instanceof Error ? error.message : "Save failed", "error");
                }
            }}>
                <MenuItem value="allow_direct">Direct or Enterprise Gateway</MenuItem>
                <MenuItem value="gateway_required">Enterprise Gateway required</MenuItem>
                <MenuItem value="direct_only">Direct providers only</MenuItem>
            </TextField>
        </Paper>
        <Button variant="contained" startIcon={<AddIcon />} onClick={() => { setEditing(null); setDialogOpen(true); }}>Add Audio Profile</Button>
        <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 260px), 1fr))", gap: 2, mt: 2 }}>
            {profiles.map(profile => <Paper key={profile._id} variant="outlined" sx={{ p: 2, minHeight: 245, display: "flex", flexDirection: "column", alignItems: "center", textAlign: "center", position: "relative" }}>
                <Chip size="small" color={profile.enabled ? "success" : "default"} label={profile.enabled ? "Enabled" : "Disabled"} sx={{ position: "absolute", top: 12, left: 12 }} />
                <Avatar variant="rounded" sx={{ width: 64, height: 64, mt: 3, mb: 2, bgcolor: "primary.main" }}><GraphicEqIcon sx={{ fontSize: 38 }} /></Avatar>
                <Typography fontWeight={700}>{profile.name}</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: "anywhere" }}>{profile.base_url}</Typography>
                <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap justifyContent="center" sx={{ mt: 2 }}>
                    <Chip size="small" variant="outlined" label={profile.route_type === "enterprise_gateway" ? `Gateway · ${profile.gateway_adapter === "mulesoft" ? "MuleSoft" : profile.gateway_adapter === "litellm" ? "LiteLLM" : "Generic"}` : "Direct"} />
                    {profile.api_style === "azure_deployment" && <Chip size="small" variant="outlined" label="Azure deployment API" />}
                    {profile.supports_input && <Chip size="small" variant="outlined" label="Speech to text" />}
                    {profile.supports_input && <Chip size="small" variant="outlined" label={`Max ${profile.max_transcription_seconds ?? 600}s`} />}
                    {profile.supports_output && <Chip size="small" variant="outlined" label="Text to speech" />}
                    {profile.has_api_key && <Chip size="small" variant="outlined" label="Key stored" />}
                    {profile.is_default && <Chip size="small" color="primary" label="Default" />}
                    {!profile.policy_allowed && <Chip size="small" color="warning" label="Blocked by policy" />}
                </Stack>
                <Box sx={{ flex: 1 }} />
                <Stack direction="row" mt={1} alignItems="center">
                    {profile.supports_input && <Tooltip title="Test transcription"><span><Button size="small" startIcon={<ScienceIcon />} disabled={!profile.enabled || !profile.policy_allowed} onClick={() => setTestProfile(profile)}>Test</Button></span></Tooltip>}
                    <IconButton aria-label={`Edit ${profile.name}`} onClick={() => { setEditing(profile); setDialogOpen(true); }}><EditIcon /></IconButton>
                    <IconButton aria-label={`Delete ${profile.name}`} color="error" onClick={async () => { try { const token = await getToken(client); if (!token) return; await delete_audio_profile(profile._id, token); await load(token); } catch (error) { showNotification(error instanceof Error ? error.message : "Delete failed", "error"); } }}><DeleteIcon /></IconButton>
                </Stack>
            </Paper>)}
        </Box>
        <AudioProfileDialog open={dialogOpen} value={editing} onClose={() => setDialogOpen(false)} onSave={async payload => {
            try {
                const token = await getToken(client);
                if (!token) return;
                await save_audio_profile(payload, token);
                await load(token);
                setDialogOpen(false);
                showNotification("Audio profile saved", "success");
            } catch (error) {
                showNotification(error instanceof Error ? error.message : "Save failed", "error");
            }
        }} />
        <AudioProfileTestDialog
            open={Boolean(testProfile)}
            profile={testProfile}
            onClose={() => setTestProfile(null)}
            onTest={async file => {
                if (!testProfile) throw new Error("Audio Profile is unavailable");
                const token = await getToken(client);
                if (!token) throw new Error("Authentication is required");
                return test_audio_profile(file, testProfile._id, token);
            }}
        />
    </Box>;
}

type AudioTestResult = { message: string; model: string; latency_ms: number; measured_seconds: number; billed_seconds: number; duration_source: string; text: string };

function AudioProfileTestDialog({ open, profile, onClose, onTest }: {
    open: boolean;
    profile: AudioProfile | null;
    onClose: () => void;
    onTest: (file: File) => Promise<AudioTestResult>;
}) {
    const fileInput = useRef<HTMLInputElement | null>(null);
    const [file, setFile] = useState<File | null>(null);
    const [status, setStatus] = useState<"idle" | "testing" | "success" | "error">("idle");
    const [result, setResult] = useState<AudioTestResult | null>(null);
    const [error, setError] = useState("");
    useEffect(() => {
        if (!open) return;
        setFile(null);
        setStatus("idle");
        setResult(null);
        setError("");
    }, [open, profile?._id]);
    const run = async () => {
        if (!file) return;
        setStatus("testing");
        setResult(null);
        setError("");
        try {
            setResult(await onTest(file));
            setStatus("success");
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Audio Profile test failed");
            setStatus("error");
        }
    };
    return <Dialog open={open} onClose={status === "testing" ? undefined : onClose} fullWidth maxWidth="sm">
        <DialogTitle>Test Audio Profile{profile ? ` — ${profile.name}` : ""}</DialogTitle>
        <DialogContent dividers>
            <Stack spacing={2}>
                <Alert severity="info">Upload an audio file to test the complete transcription route. The audio and result text are shown only for this test and are not stored.</Alert>
                <input ref={fileInput} hidden type="file" accept="audio/mpeg,audio/mp4,audio/ogg,audio/wav,audio/webm" onChange={event => {
                    setFile(event.target.files?.[0] ?? null);
                    setStatus("idle");
                    setResult(null);
                    setError("");
                    event.target.value = "";
                }} />
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems={{ sm: "center" }}>
                    <Button variant="outlined" onClick={() => fileInput.current?.click()} disabled={status === "testing"}>Select audio file</Button>
                    <Typography variant="body2" color={file ? "text.primary" : "text.secondary"} sx={{ overflowWrap: "anywhere" }}>{file?.name ?? "No file selected"}</Typography>
                </Stack>
                {status === "testing" && <Alert severity="info" icon={<CircularProgress size={20} />}>Transcribing audio…</Alert>}
                {status === "error" && <Alert severity="error">{error}</Alert>}
                {status === "success" && result && <>
                    <Alert severity="success">{result.message} · {result.model} · {result.measured_seconds.toFixed(2)} seconds measured · {result.billed_seconds.toFixed(2)} seconds billed · {result.latency_ms} ms</Alert>
                    <TextField label="Result text" value={result.text} multiline minRows={5} fullWidth InputProps={{ readOnly: true }} />
                </>}
            </Stack>
        </DialogContent>
        <DialogActions>
            <Button onClick={onClose} disabled={status === "testing"}>Close</Button>
            <Button variant="contained" onClick={() => void run()} disabled={!file || status === "testing"}>{status === "testing" ? "Testing…" : "Run test"}</Button>
        </DialogActions>
    </Dialog>;
}

function AudioProfileDialog({ open, value, onClose, onSave }: { open: boolean; value: AudioProfile | null; onClose: () => void; onSave: (payload: unknown) => void }) {
    const [form, setForm] = useState<Record<string, string | boolean>>({});
    useEffect(() => {
        if (!open) return;
        setForm({
            name: value?.name ?? "",
            provider_type: "openai_compatible",
            api_style: value?.api_style ?? "openai_v1",
            azure_api_version: value?.azure_api_version ?? "2025-03-01-preview",
            route_type: value?.route_type ?? "direct",
            gateway_adapter: value?.gateway_adapter ?? "generic_openai",
            auth_type: value?.auth_type ?? (value?.has_api_key ? "bearer" : "none"),
            credential_id: value?.credential_id ?? "",
            api_key_header: value?.api_key_header ?? "X-API-Key",
            client_id_header: value?.client_id_header ?? "client_id",
            client_secret_header: value?.client_secret_header ?? "client_secret",
            base_url: value?.base_url ?? "",
            transcription_path: value?.transcription_path ?? "/audio/transcriptions",
            speech_path: value?.speech_path ?? "/audio/speech",
            transcription_model: value?.transcription_model ?? "",
            max_transcription_seconds: value?.max_transcription_seconds?.toString() ?? "600",
            transcription_timeout_seconds: value?.transcription_timeout_seconds?.toString() ?? "120",
            speech_model: value?.speech_model ?? "",
            voice: value?.voice ?? "alloy",
            supports_input: value?.supports_input ?? true,
            supports_output: value?.supports_output ?? true,
            enabled: value?.enabled ?? true,
            is_default: value?.is_default ?? false,
            api_key: "",
            transcription_price_per_minute_usd: value?.transcription_price_per_minute_usd?.toString() ?? "",
            speech_price_per_1m_characters_usd: value?.speech_price_per_1m_characters_usd?.toString() ?? ""
        });
    }, [open, value]);
    const field = (name: string) => String(form[name] ?? "");
    const checked = (name: string) => form[name] !== false;
    const set = (name: string, next: string | boolean) => setForm(current => ({ ...current, [name]: next }));
    const invalid = !field("name").trim() || !field("base_url").trim() || (!checked("supports_input") && !checked("supports_output")) || (checked("supports_input") && !field("transcription_model").trim()) || (checked("supports_output") && !field("speech_model").trim()) || (field("api_style") === "azure_deployment" && !field("azure_api_version").trim()) || (field("auth_type") === "client_credentials_headers" && !field("credential_id").trim()) || (field("auth_type") !== "none" && !value?.has_api_key && !field("api_key").trim());
    return <Dialog open={open} onClose={onClose} fullWidth maxWidth="md">
        <DialogTitle>{value ? "Edit" : "Add"} Audio Profile</DialogTitle>
        <DialogContent dividers><Stack spacing={2}>
            <TextField label="Profile name" value={field("name")} onChange={event => set("name", event.target.value)} />
            <TextField select label="Provider type" value="openai_compatible" disabled><MenuItem value="openai_compatible">OpenAI-compatible API</MenuItem></TextField>
            <TextField select label="API style" value={field("api_style")} onChange={event => {
                const apiStyle = event.target.value;
                setForm(current => ({
                    ...current,
                    api_style: apiStyle,
                    ...(apiStyle === "azure_deployment" ? {
                        auth_type: "api_key_header",
                        api_key_header: "api-key",
                        transcription_path: "/audio/transcriptions",
                        speech_path: "/audio/speech"
                    } : {})
                }));
            }}>
                <MenuItem value="openai_v1">OpenAI-compatible v1</MenuItem>
                <MenuItem value="azure_deployment">Azure OpenAI deployment API</MenuItem>
            </TextField>
            <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                <TextField fullWidth select label="Route" value={field("route_type")} onChange={event => set("route_type", event.target.value)}>
                    <MenuItem value="direct">Direct provider</MenuItem>
                    <MenuItem value="enterprise_gateway">Enterprise Gateway</MenuItem>
                </TextField>
                <TextField fullWidth select label="Gateway adapter" value={field("gateway_adapter")} disabled={field("route_type") !== "enterprise_gateway"} onChange={event => set("gateway_adapter", event.target.value)}>
                    <MenuItem value="mulesoft">MuleSoft API Gateway</MenuItem>
                    <MenuItem value="litellm">LiteLLM</MenuItem>
                    <MenuItem value="generic_openai">Generic OpenAI-compatible</MenuItem>
                </TextField>
            </Stack>
            <TextField label={field("api_style") === "azure_deployment" ? "Azure resource endpoint" : "Base URL"} value={field("base_url")} onChange={event => set("base_url", event.target.value)} helperText={field("api_style") === "azure_deployment" ? "Example: https://your-resource.cognitiveservices.azure.com (no /openai path or query string)" : "Example: http://speech-server:8000/v1 or your external AI gateway URL"} />
            {field("api_style") === "azure_deployment" ? <TextField label="Azure API version" value={field("azure_api_version")} onChange={event => set("azure_api_version", event.target.value)} helperText="Use the API version shown by Azure for this deployment" /> : <Stack direction={{ xs: "column", md: "row" }} spacing={1}><TextField fullWidth label="Transcription path" value={field("transcription_path")} onChange={event => set("transcription_path", event.target.value)} /><TextField fullWidth label="Speech path" value={field("speech_path")} onChange={event => set("speech_path", event.target.value)} /></Stack>}
            <Stack direction={{ xs: "column", md: "row" }} spacing={1}><TextField fullWidth label={field("api_style") === "azure_deployment" ? "Transcription deployment name" : "Transcription model"} value={field("transcription_model")} disabled={!checked("supports_input")} onChange={event => set("transcription_model", event.target.value)} /><TextField fullWidth label={field("api_style") === "azure_deployment" ? "Speech deployment name" : "Speech model"} value={field("speech_model")} disabled={!checked("supports_output")} onChange={event => set("speech_model", event.target.value)} /></Stack>
            <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                <TextField fullWidth type="number" label="Maximum clip duration (seconds)" value={field("max_transcription_seconds")} disabled={!checked("supports_input")} onChange={event => set("max_transcription_seconds", event.target.value)} inputProps={{ min: 10, max: 3600, step: 1 }} helperText="Server-enforced; default 600 seconds" />
                <TextField fullWidth type="number" label="Provider timeout (seconds)" value={field("transcription_timeout_seconds")} disabled={!checked("supports_input")} onChange={event => set("transcription_timeout_seconds", event.target.value)} inputProps={{ min: 10, max: 900, step: 1 }} helperText="Maximum wait for STT response" />
            </Stack>
            <TextField label="Default voice" value={field("voice")} disabled={!checked("supports_output")} onChange={event => set("voice", event.target.value)} />
            <TextField select label="Authentication" value={field("auth_type")} onChange={event => set("auth_type", event.target.value)}>
                <MenuItem value="none">None (private network)</MenuItem>
                <MenuItem value="bearer">Bearer token</MenuItem>
                <MenuItem value="api_key_header">API key header</MenuItem>
                <MenuItem value="client_credentials_headers">Client ID and secret headers</MenuItem>
            </TextField>
            {field("auth_type") === "api_key_header" && <TextField label="API key header" value={field("api_key_header")} onChange={event => set("api_key_header", event.target.value)} />}
            {field("auth_type") === "client_credentials_headers" && <>
                <TextField label="Client ID" value={field("credential_id")} onChange={event => set("credential_id", event.target.value)} />
                <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                    <TextField fullWidth label="Client ID header" value={field("client_id_header")} onChange={event => set("client_id_header", event.target.value)} />
                    <TextField fullWidth label="Client secret header" value={field("client_secret_header")} onChange={event => set("client_secret_header", event.target.value)} />
                </Stack>
            </>}
            {field("auth_type") !== "none" && <TextField type="password" autoComplete="new-password" label={value?.has_api_key ? "New secret (leave blank to keep existing)" : "Secret"} value={field("api_key")} onChange={event => set("api_key", event.target.value)} helperText="Encrypted with the system application-data key" />}
            <Typography fontWeight={700}>Cost settings (USD)</Typography>
            <Stack direction={{ xs: "column", md: "row" }} spacing={1}><TextField fullWidth type="number" label="Transcription per minute" value={field("transcription_price_per_minute_usd")} onChange={event => set("transcription_price_per_minute_usd", event.target.value)} inputProps={{ min: 0, step: "any" }} /><TextField fullWidth type="number" label="Speech per 1M characters" value={field("speech_price_per_1m_characters_usd")} onChange={event => set("speech_price_per_1m_characters_usd", event.target.value)} inputProps={{ min: 0, step: "any" }} /></Stack>
            <Stack direction={{ xs: "column", sm: "row" }}><FormControlLabel control={<Switch checked={checked("supports_input")} onChange={event => set("supports_input", event.target.checked)} />} label="Speech to text" /><FormControlLabel control={<Switch checked={checked("supports_output")} onChange={event => set("supports_output", event.target.checked)} />} label="Text to speech" /><FormControlLabel control={<Switch checked={checked("enabled")} onChange={event => set("enabled", event.target.checked)} />} label="Enabled" /><FormControlLabel control={<Switch checked={checked("is_default")} onChange={event => set("is_default", event.target.checked)} />} label="Default" /></Stack>
        </Stack></DialogContent>
        <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={invalid} onClick={() => onSave({ ...form, profile_id: value?._id })}>Save</Button></DialogActions>
    </Dialog>;
}
