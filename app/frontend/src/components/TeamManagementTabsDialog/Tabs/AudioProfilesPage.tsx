import { useEffect, useState } from "react";
import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/Delete";
import EditIcon from "@mui/icons-material/Edit";
import GraphicEqIcon from "@mui/icons-material/GraphicEq";
import {
    Alert,
    Avatar,
    Box,
    Button,
    Chip,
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
    Typography
} from "@mui/material";
import { useMsal } from "@azure/msal-react";

import { delete_audio_profile, get_audio_profiles, save_audio_profile } from "../../../api/api";
import { getToken } from "../../../authConfig";
import { useNotification } from "../../../utill/NotificationProvider";

interface AudioProfile {
    _id: string;
    name: string;
    provider_type: "openai_compatible";
    base_url: string;
    transcription_path: string;
    speech_path: string;
    transcription_model: string;
    speech_model: string;
    voice: string;
    supports_input: boolean;
    supports_output: boolean;
    enabled: boolean;
    is_default: boolean;
    has_api_key: boolean;
    transcription_price_per_minute_usd?: number | null;
    speech_price_per_1m_characters_usd?: number | null;
}

export function AudioProfilesPage() {
    const client = useMsal().instance;
    const { showNotification } = useNotification();
    const [profiles, setProfiles] = useState<AudioProfile[]>([]);
    const [editing, setEditing] = useState<AudioProfile | null>(null);
    const [dialogOpen, setDialogOpen] = useState(false);
    const load = async (token?: string) => {
        const resolved = token ?? await getToken(client);
        if (resolved) setProfiles(await get_audio_profiles(resolved));
    };
    useEffect(() => { load().catch(error => showNotification(error.message, "error")); }, []);

    return <Box sx={{ p: { xs: 2, sm: 3 }, height: "100%", overflowY: "auto" }}>
        <Typography variant="h6">Audio profiles</Typography>
        <Typography variant="body2" color="text.secondary">System-wide speech-to-text and text-to-speech services used by Chat and Agent Playground.</Typography>
        <Alert severity="info" sx={{ my: 2 }}>OpenAI-compatible speech endpoints work with external gateways and local speech servers. API keys are encrypted. Audio and transcripts are not stored in Usage Analytics.</Alert>
        <Button variant="contained" startIcon={<AddIcon />} onClick={() => { setEditing(null); setDialogOpen(true); }}>Add Audio Profile</Button>
        <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 260px), 1fr))", gap: 2, mt: 2 }}>
            {profiles.map(profile => <Paper key={profile._id} variant="outlined" sx={{ p: 2, minHeight: 245, display: "flex", flexDirection: "column", alignItems: "center", textAlign: "center", position: "relative" }}>
                <Chip size="small" color={profile.enabled ? "success" : "default"} label={profile.enabled ? "Enabled" : "Disabled"} sx={{ position: "absolute", top: 12, left: 12 }} />
                <Avatar variant="rounded" sx={{ width: 64, height: 64, mt: 3, mb: 2, bgcolor: "primary.main" }}><GraphicEqIcon sx={{ fontSize: 38 }} /></Avatar>
                <Typography fontWeight={700}>{profile.name}</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: "anywhere" }}>{profile.base_url}</Typography>
                <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap justifyContent="center" sx={{ mt: 2 }}>
                    {profile.supports_input && <Chip size="small" variant="outlined" label="Speech to text" />}
                    {profile.supports_output && <Chip size="small" variant="outlined" label="Text to speech" />}
                    {profile.has_api_key && <Chip size="small" variant="outlined" label="Key stored" />}
                    {profile.is_default && <Chip size="small" color="primary" label="Default" />}
                </Stack>
                <Box sx={{ flex: 1 }} />
                <Stack direction="row" mt={1}>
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
    </Box>;
}

function AudioProfileDialog({ open, value, onClose, onSave }: { open: boolean; value: AudioProfile | null; onClose: () => void; onSave: (payload: unknown) => void }) {
    const [form, setForm] = useState<Record<string, string | boolean>>({});
    useEffect(() => {
        if (!open) return;
        setForm({
            name: value?.name ?? "",
            provider_type: "openai_compatible",
            base_url: value?.base_url ?? "",
            transcription_path: value?.transcription_path ?? "/audio/transcriptions",
            speech_path: value?.speech_path ?? "/audio/speech",
            transcription_model: value?.transcription_model ?? "",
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
    const invalid = !field("name").trim() || !field("base_url").trim() || (!checked("supports_input") && !checked("supports_output")) || (checked("supports_input") && !field("transcription_model").trim()) || (checked("supports_output") && !field("speech_model").trim());
    return <Dialog open={open} onClose={onClose} fullWidth maxWidth="md">
        <DialogTitle>{value ? "Edit" : "Add"} Audio Profile</DialogTitle>
        <DialogContent dividers><Stack spacing={2}>
            <TextField label="Profile name" value={field("name")} onChange={event => set("name", event.target.value)} />
            <TextField select label="Provider type" value="openai_compatible" disabled><MenuItem value="openai_compatible">OpenAI-compatible API</MenuItem></TextField>
            <TextField label="Base URL" value={field("base_url")} onChange={event => set("base_url", event.target.value)} helperText="Example: http://speech-server:8000/v1 or your external AI gateway URL" />
            <Stack direction={{ xs: "column", md: "row" }} spacing={1}><TextField fullWidth label="Transcription path" value={field("transcription_path")} onChange={event => set("transcription_path", event.target.value)} /><TextField fullWidth label="Speech path" value={field("speech_path")} onChange={event => set("speech_path", event.target.value)} /></Stack>
            <Stack direction={{ xs: "column", md: "row" }} spacing={1}><TextField fullWidth label="Transcription model" value={field("transcription_model")} disabled={!checked("supports_input")} onChange={event => set("transcription_model", event.target.value)} /><TextField fullWidth label="Speech model" value={field("speech_model")} disabled={!checked("supports_output")} onChange={event => set("speech_model", event.target.value)} /></Stack>
            <TextField label="Default voice" value={field("voice")} disabled={!checked("supports_output")} onChange={event => set("voice", event.target.value)} />
            <TextField type="password" autoComplete="new-password" label={value?.has_api_key ? "New API key (leave blank to keep existing)" : "API key (optional)"} value={field("api_key")} onChange={event => set("api_key", event.target.value)} />
            <Typography fontWeight={700}>Cost settings (USD)</Typography>
            <Stack direction={{ xs: "column", md: "row" }} spacing={1}><TextField fullWidth type="number" label="Transcription per minute" value={field("transcription_price_per_minute_usd")} onChange={event => set("transcription_price_per_minute_usd", event.target.value)} inputProps={{ min: 0, step: "any" }} /><TextField fullWidth type="number" label="Speech per 1M characters" value={field("speech_price_per_1m_characters_usd")} onChange={event => set("speech_price_per_1m_characters_usd", event.target.value)} inputProps={{ min: 0, step: "any" }} /></Stack>
            <Stack direction={{ xs: "column", sm: "row" }}><FormControlLabel control={<Switch checked={checked("supports_input")} onChange={event => set("supports_input", event.target.checked)} />} label="Speech to text" /><FormControlLabel control={<Switch checked={checked("supports_output")} onChange={event => set("supports_output", event.target.checked)} />} label="Text to speech" /><FormControlLabel control={<Switch checked={checked("enabled")} onChange={event => set("enabled", event.target.checked)} />} label="Enabled" /><FormControlLabel control={<Switch checked={checked("is_default")} onChange={event => set("is_default", event.target.checked)} />} label="Default" /></Stack>
        </Stack></DialogContent>
        <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={invalid} onClick={() => onSave({ ...form, profile_id: value?._id })}>Save</Button></DialogActions>
    </Dialog>;
}
