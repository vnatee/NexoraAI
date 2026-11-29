import { useEffect, useRef, useState } from "react";
import { Button, Spinner, Tooltip } from "@fluentui/react-components";
import { ArrowUpload24Regular, Mic24Filled, Mic24Regular } from "@fluentui/react-icons";

import { get_audio_options, transcribeAudioApi } from "../../api/api";

type AudioOption = {
    profile_id: string;
    name: string;
    supports_input: boolean;
    is_default: boolean;
};

export function ManagedAudioInput({ updateQuestion, getAccessToken, agentId, disabled = false }: {
    updateQuestion: React.Dispatch<React.SetStateAction<string>>;
    getAccessToken?: () => Promise<string | undefined>;
    agentId?: string;
    disabled?: boolean;
}) {
    const [profile, setProfile] = useState<AudioOption | null>(null);
    const [recording, setRecording] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const fileInput = useRef<HTMLInputElement>(null);
    const recorder = useRef<MediaRecorder | null>(null);
    const stream = useRef<MediaStream | null>(null);
    const chunks = useRef<Blob[]>([]);

    useEffect(() => {
        let active = true;
        void (async () => {
            try {
                const token = await getAccessToken?.();
                if (!token) return;
                const options = await get_audio_options(token, agentId) as AudioOption[];
                const selected = options.find(item => item.is_default && item.supports_input) ?? null;
                if (active) setProfile(selected);
            } catch {
                if (active) setProfile(null);
            }
        })();
        return () => {
            active = false;
            recorder.current?.stop();
            stream.current?.getTracks().forEach(track => track.stop());
        };
    }, [getAccessToken, agentId]);

    const submit = async (blob: Blob) => {
        if (!profile) return;
        setBusy(true);
        setError("");
        try {
            const token = await getAccessToken?.();
            if (!token) throw new Error("Authentication is required");
            const mimeType = blob.type.split(";", 1)[0] || "audio/webm";
            const extension = mimeType.includes("ogg") ? "ogg" : mimeType.includes("mp4") ? "m4a" : "webm";
            const result = await transcribeAudioApi(new File([blob], `recording.${extension}`, { type: mimeType }), profile.profile_id, token, agentId);
            updateQuestion(current => current ? `${current.trim()} ${result.text}` : result.text);
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Audio transcription failed");
        } finally {
            setBusy(false);
        }
    };

    const toggleRecording = async () => {
        if (recording) {
            recorder.current?.stop();
            setRecording(false);
            return;
        }
        setError("");
        let media: MediaStream;
        try {
            media = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Microphone access was denied");
            return;
        }
        const next = new MediaRecorder(media);
        stream.current = media;
        chunks.current = [];
        next.ondataavailable = event => { if (event.data.size) chunks.current.push(event.data); };
        next.onstop = () => {
            media.getTracks().forEach(track => track.stop());
            stream.current = null;
            const blob = new Blob(chunks.current, { type: next.mimeType || "audio/webm" });
            void submit(blob);
        };
        recorder.current = next;
        next.start();
        setRecording(true);
    };

    if (!profile) return null;
    const recordingAvailable = typeof navigator !== "undefined"
        && Boolean(navigator.mediaDevices)
        && typeof MediaRecorder !== "undefined";
    return <>
        <input ref={fileInput} hidden type="file" accept="audio/mpeg,audio/mp4,audio/ogg,audio/wav,audio/webm" onChange={event => {
            const file = event.target.files?.[0];
            if (file) void submit(file);
            event.target.value = "";
        }} />
        {recordingAvailable && <Tooltip content={error || (recording ? "Stop and transcribe" : `Record audio with ${profile.name}`)} relationship="label">
            <Button size="large" appearance={recording ? "primary" : "subtle"} icon={busy ? <Spinner size="tiny" /> : recording ? <Mic24Filled /> : <Mic24Regular />} disabled={disabled || busy} onClick={() => void toggleRecording()} />
        </Tooltip>}
        <Tooltip content={error || `Upload an audio file with ${profile.name}`} relationship="label">
            <Button size="large" appearance="subtle" icon={<ArrowUpload24Regular />} disabled={disabled || busy || recording} onClick={() => fileInput.current?.click()} />
        </Tooltip>
    </>;
}
