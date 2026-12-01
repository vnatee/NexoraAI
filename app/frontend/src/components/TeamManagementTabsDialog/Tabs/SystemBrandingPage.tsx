import { ChangeEvent, useEffect, useRef, useState } from "react";
import { Alert, Box, Button, CircularProgress, Paper, Stack, Typography } from "@mui/material";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import UploadFileIcon from "@mui/icons-material/UploadFile";
import { useMsal } from "@azure/msal-react";

import fallbackLogo from "../../../../public/insight_sphere_new.png";
import { getSystemBranding, resetSystemLogo, uploadSystemLogo } from "../../../api/api";
import { SystemBrandingSettings } from "../../../api/models";
import { getToken } from "../../../authConfig";


export function SystemBrandingPage() {
    const { instance } = useMsal();
    const inputRef = useRef<HTMLInputElement>(null);
    const [settings, setSettings] = useState<SystemBrandingSettings | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");

    const load = () => getSystemBranding().then(setSettings).catch(caught => setError(caught instanceof Error ? caught.message : "Unable to load branding"));
    useEffect(() => void load(), []);

    const changed = async (event: ChangeEvent<HTMLInputElement>) => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (!file) return;
        setError(""); setMessage("");
        if (file.size > 2 * 1024 * 1024) {
            setError("Logo must be 2 MB or smaller.");
            return;
        }
        try {
            setBusy(true);
            const token = await getToken(instance);
            if (!token) throw new Error("Your session has expired.");
            setSettings(await uploadSystemLogo(file, token));
            setMessage("System logo updated.");
            window.dispatchEvent(new Event("insightsphere-branding-changed"));
        } catch (caught) {
            setError(caught instanceof Error ? caught.message : "Unable to upload logo");
        } finally { setBusy(false); }
    };

    const reset = async () => {
        setError(""); setMessage("");
        try {
            setBusy(true);
            const token = await getToken(instance);
            if (!token) throw new Error("Your session has expired.");
            setSettings(await resetSystemLogo(token));
            setMessage("Default InsightSphere logo restored.");
            window.dispatchEvent(new Event("insightsphere-branding-changed"));
        } catch (caught) {
            setError(caught instanceof Error ? caught.message : "Unable to reset logo");
        } finally { setBusy(false); }
    };

    return <Stack spacing={2}>
        <Box>
            <Typography variant="h6">System branding</Typography>
            <Typography color="text.secondary">The organization logo appears on the sign-in page and application header for every user.</Typography>
        </Box>
        {error && <Alert severity="error">{error}</Alert>}
        {message && <Alert severity="success">{message}</Alert>}
        <Paper variant="outlined" sx={{ p: 3 }}>
            <Stack spacing={2} alignItems="flex-start">
                <Typography fontWeight={600}>Logo preview</Typography>
                <Box sx={{ width: "100%", minHeight: 120, p: 2, bgcolor: "background.default", border: "1px dashed", borderColor: "divider", borderRadius: 1, display: "flex", alignItems: "center", justifyContent: "center" }}>
                    <Box component="img" src={settings?.logo_url || fallbackLogo} alt="System logo preview" sx={{ maxWidth: "100%", maxHeight: 100, objectFit: "contain" }} />
                </Box>
                <Typography variant="body2" color="text.secondary">PNG, JPEG, or WebP. Maximum 2 MB. The server removes image metadata, trims transparent padding, and creates a safe PNG without stretching the logo.</Typography>
                <input ref={inputRef} hidden type="file" accept="image/png,image/jpeg,image/webp" onChange={changed} />
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
                    <Button variant="contained" startIcon={busy ? <CircularProgress size={16} /> : <UploadFileIcon />} disabled={busy} onClick={() => inputRef.current?.click()}>Upload logo</Button>
                    <Button variant="outlined" color="inherit" startIcon={<DeleteOutlineIcon />} disabled={busy || !settings?.has_logo} onClick={reset}>Restore default</Button>
                </Stack>
            </Stack>
        </Paper>
    </Stack>;
}
