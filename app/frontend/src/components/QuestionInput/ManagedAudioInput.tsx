import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Spinner, Tooltip } from "@fluentui/react-components";
import { Mic24Filled, Mic24Regular } from "@fluentui/react-icons";

import { get_audio_options, transcribeAudioApi } from "../../api/api";

type AudioOption = {
    profile_id: string;
    name: string;
    supports_input: boolean;
    is_default: boolean;
};

export function ManagedAudioInput({
    updateQuestion,
    getAccessToken,
    agentId,
    disabled = false,
    onAvailabilityChange,
    registerAudioFileHandler
}: {
    updateQuestion: React.Dispatch<React.SetStateAction<string>>;
    getAccessToken?: () => Promise<string | undefined>;
    agentId?: string;
    disabled?: boolean;
    onAvailabilityChange?: (available: boolean) => void;
    registerAudioFileHandler?: (handler: ((file: File) => Promise<void>) | null) => void;
}) {
    const [profile, setProfile] = useState<AudioOption | null>(null);
    const [recording, setRecording] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const recorder = useRef<MediaRecorder | null>(null);
    const stream = useRef<MediaStream | null>(null);
    const chunks = useRef<Blob[]>([]);

    useEffect(() => {
        let active = true;
        setProfile(null);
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

    const submit = useCallback(async (blob: Blob) => {
        if (!profile) throw new Error("Select an Audio Profile for this Agent before adding audio.");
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
            const failure = reason instanceof Error ? reason : new Error("Audio transcription failed");
            setError(failure.message);
            throw failure;
        } finally {
            setBusy(false);
        }
    }, [agentId, getAccessToken, profile, updateQuestion]);

    useEffect(() => {
        const available = Boolean(profile?.supports_input);
        onAvailabilityChange?.(available);
        registerAudioFileHandler?.(available ? (file: File) => submit(file) : null);
        return () => {
            onAvailabilityChange?.(false);
            registerAudioFileHandler?.(null);
        };
    }, [onAvailabilityChange, profile, registerAudioFileHandler, submit]);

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
            void submit(blob).catch(() => undefined);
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
        {recordingAvailable && <Tooltip content={error || (recording ? "Stop and transcribe" : `Record audio with ${profile.name}`)} relationship="label">
            <Button size="large" appearance={recording ? "primary" : "subtle"} icon={busy ? <Spinner size="tiny" /> : recording ? <Mic24Filled /> : <Mic24Regular />} disabled={disabled || busy} onClick={() => void toggleRecording()} />
        </Tooltip>}
    </>;
}
