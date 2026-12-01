import { useCallback, useEffect, useRef, useState } from "react";
import { Button, Spinner, Tooltip } from "@fluentui/react-components";
import { Mic24Regular, RecordStop24Filled } from "@fluentui/react-icons";

import { get_audio_options, transcribeAudioApi } from "../../api/api";
import { PreparedAudioInput } from "../../api/models";

type AudioOption = {
    profile_id: string;
    name: string;
    supports_input: boolean;
    is_default: boolean;
};

export function ManagedAudioInput({
    getAccessToken,
    agentId,
    conversationId,
    scope = "chat",
    disabled = false,
    onAvailabilityChange,
    registerAudioFileHandler,
    onRecordingReady
}: {
    getAccessToken?: () => Promise<string | undefined>;
    agentId?: string;
    conversationId: string;
    scope?: "chat" | "playground";
    disabled?: boolean;
    onAvailabilityChange?: (available: boolean) => void;
    registerAudioFileHandler?: (handler: ((file: File, persist: boolean) => Promise<{ text?: string; attachment?: PreparedAudioInput }>) | null) => void;
    onRecordingReady?: (file: File) => void;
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

    const requestTranscription = useCallback(async (audioFile: File, persist: boolean) => {
        if (!profile) throw new Error("Select an Audio Profile for this Agent before adding audio.");
        setBusy(true);
        setError("");
        try {
            const token = await getAccessToken?.();
            if (!token) throw new Error("Authentication is required");
            return await transcribeAudioApi(
                audioFile,
                profile.profile_id,
                token,
                agentId,
                persist ? conversationId : undefined,
                scope
            );
        } catch (reason) {
            const failure = reason instanceof Error ? reason : new Error("Audio transcription failed");
            setError(failure.message);
            throw failure;
        } finally {
            setBusy(false);
        }
    }, [agentId, conversationId, getAccessToken, profile, scope]);

    useEffect(() => {
        const available = Boolean(profile?.supports_input);
        onAvailabilityChange?.(available);
        registerAudioFileHandler?.(available ? requestTranscription : null);
        return () => {
            onAvailabilityChange?.(false);
            registerAudioFileHandler?.(null);
        };
    }, [onAvailabilityChange, profile, registerAudioFileHandler, requestTranscription]);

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
            const mimeType = (next.mimeType || "audio/webm").split(";", 1)[0];
            const extension = mimeType.includes("ogg") ? "ogg" : mimeType.includes("mp4") ? "m4a" : "webm";
            const file = new File(chunks.current, `recording.${extension}`, { type: mimeType });
            onRecordingReady?.(file);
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
        {recordingAvailable && <Tooltip content={error || (busy ? "Transcribing audio" : recording ? "Stop recording" : "Record audio")} relationship="label">
            <Button
                size="large"
                appearance={recording ? "primary" : "subtle"}
                aria-label={recording ? "Stop recording" : "Record audio"}
                style={recording ? { backgroundColor: "#d13438", color: "#ffffff" } : undefined}
                icon={busy ? <Spinner size="tiny" /> : recording ? <RecordStop24Filled /> : <Mic24Regular />}
                disabled={disabled || busy}
                onClick={() => void toggleRecording()}
            />
        </Tooltip>}
    </>;
}
