import { useCallback, useState, useEffect, useContext, useRef } from "react";
import { Stack, TextField } from "@fluentui/react";
import { Button, Spinner, Tooltip } from "@fluentui/react-components";
import { Attach24Regular, Dismiss16Regular, Document24Regular, RecordStop24Filled, Send28Filled } from "@fluentui/react-icons";
import { useTranslation } from "react-i18next";

import styles from "./QuestionInput.module.css";
import { SpeechInput } from "./SpeechInput";
import { ManagedAudioInput } from "./ManagedAudioInput";
import { LoginContext } from "../../loginContext";
import { requireLogin } from "../../authConfig";
import {
    deleteAudioAttachmentApi,
    deleteChatDocumentApi,
    listAudioAttachmentsApi,
    listChatDocumentsApi,
    uploadChatDocumentApi
} from "../../api/api";
import { ChatAttachmentInput, ChatDocumentAttachment, EvidenceMatrixOptions, PreparedAudioInput } from "../../api/models";

const ACCEPTED_IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
const MAX_IMAGE_COUNT = 4;
const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const MAX_TOTAL_BYTES = 20 * 1024 * 1024;
const ACCEPTED_DOCUMENT_EXTENSIONS = new Set(["pdf", "docx", "pptx", "xlsx", "txt", "csv", "md"]);
const ACCEPTED_AUDIO_TYPES = new Set(["audio/mpeg", "audio/mp4", "video/mp4", "audio/ogg", "audio/wav", "audio/x-wav", "audio/webm"]);
const ACCEPTED_AUDIO_EXTENSIONS = new Set(["mp3", "m4a", "mp4", "ogg", "wav", "webm"]);
const MAX_DOCUMENT_COUNT = 10;
const MAX_DOCUMENT_BYTES = 25 * 1024 * 1024;
const MAX_AUDIO_BYTES = 25 * 1024 * 1024;
const DOCUMENT_POLL_INTERVAL_MS = 1_000;
const DOCUMENT_POLL_ATTEMPTS = 120;

type DocumentDraftStatus = "draft" | "uploading" | "processing" | "ready" | "failed";

type DocumentDraft = {
    uploadId: string;
    file: File;
    status: DocumentDraftStatus;
    attachment?: ChatDocumentAttachment;
    error?: string;
};

type AudioDraft = {
    id: string;
    file: File;
    source: "attachment" | "microphone";
    status: "draft" | "transcribing" | "failed";
    error?: string;
};

interface Props {
    onSend: (
        question: string,
        attachments?: ChatAttachmentInput[],
        documents?: ChatDocumentAttachment[],
        evidenceOptions?: EvidenceMatrixOptions,
        audio?: PreparedAudioInput[]
    ) => void | Promise<void>;
    isRunning?: boolean;
    onStop?: () => void;
    disabled: boolean;
    disabledReason?: string;
    initQuestion?: string;
    placeholder?: string;
    clearOnSend?: boolean;
    showSpeechInput?: boolean;
    imagesAvailable?: boolean;
    imageDisabledReason?: string;
    showAttachmentButton?: boolean;
    attachmentDisabledReason?: string;
    conversationId: string;
    audioScope?: "chat" | "playground";
    agentId?: string;
    documentsAvailable?: boolean;
    getAccessToken?: () => Promise<string | undefined>;
}

export const QuestionInput = ({
    onSend,
    isRunning = false,
    onStop,
    disabled,
    disabledReason,
    placeholder,
    clearOnSend,
    initQuestion,
    showSpeechInput,
    imagesAvailable = false,
    imageDisabledReason,
    showAttachmentButton = false,
    attachmentDisabledReason,
    conversationId,
    audioScope = "chat",
    agentId,
    documentsAvailable = false,
    getAccessToken
}: Props) => {
    const [question, setQuestion] = useState<string>("");
    const { loggedIn } = useContext(LoginContext);
    const { t } = useTranslation();
    const [isComposing, setIsComposing] = useState(false);
    const [attachments, setAttachments] = useState<ChatAttachmentInput[]>([]);
    const [documents, setDocuments] = useState<DocumentDraft[]>([]);
    const [attachmentError, setAttachmentError] = useState("");
    const [isPreparingDocuments, setIsPreparingDocuments] = useState(false);
    const [isPreparingAudio, setIsPreparingAudio] = useState(false);
    const [audioDrafts, setAudioDrafts] = useState<AudioDraft[]>([]);
    const [conversationAudio, setConversationAudio] = useState<PreparedAudioInput[]>([]);
    const [selectedAudioIds, setSelectedAudioIds] = useState<Set<string>>(new Set());
    const [evidenceMatrix, setEvidenceMatrix] = useState(false);
    const [attachmentEvidenceScope, setAttachmentEvidenceScope] = useState<EvidenceMatrixOptions["attachmentEvidenceScope"]>("knowledge_only");
    const [audioAvailable, setAudioAvailable] = useState(false);
    const fileInputRef = useRef<HTMLInputElement>(null);
    const audioFileHandlerRef = useRef<((file: File, persist: boolean) => Promise<{ text?: string; attachment?: PreparedAudioInput }>) | null>(null);
    const conversationIdRef = useRef(conversationId);
    const getAccessTokenRef = useRef(getAccessToken);

    const registerAudioFileHandler = useCallback((handler: ((file: File, persist: boolean) => Promise<{ text?: string; attachment?: PreparedAudioInput }>) | null) => {
        audioFileHandlerRef.current = handler;
    }, []);

    useEffect(() => {
        initQuestion && setQuestion(initQuestion);
    }, [initQuestion]);

    useEffect(() => {
        getAccessTokenRef.current = getAccessToken;
    }, [getAccessToken]);

    useEffect(() => {
        conversationIdRef.current = conversationId;
        setDocuments([]);
        setAudioDrafts([]);
        setConversationAudio([]);
        setSelectedAudioIds(new Set());
        setIsPreparingAudio(false);
        setEvidenceMatrix(false);
        setAttachmentError("");
    }, [conversationId]);

    useEffect(() => {
        let active = true;
        if (!audioAvailable) return () => { active = false; };
        void (async () => {
            try {
                const token = await getAccessTokenRef.current?.();
                if (!token) return;
                const items = await listAudioAttachmentsApi(conversationId, token);
                if (!active) return;
                setConversationAudio(items);
                setSelectedAudioIds(new Set(items.map(item => item.id)));
            } catch (error) {
                if (active) setAttachmentError(error instanceof Error ? error.message : "Unable to load conversation audio.");
            }
        })();
        return () => { active = false; };
    }, [audioAvailable, conversationId]);

    const updateDocument = (uploadId: string, update: Partial<DocumentDraft>) => {
        setDocuments(items => items.map(item => (item.uploadId === uploadId ? { ...item, ...update } : item)));
    };

    const updateAudioDraft = (id: string, update: Partial<AudioDraft>) => {
        setAudioDrafts(items => items.map(item => (item.id === id ? { ...item, ...update } : item)));
    };

    const prepareDocuments = async (): Promise<ChatDocumentAttachment[]> => {
        if (!documents.length) return [];
        if (!documentsAvailable) throw new Error("Private document attachments are not enabled for this deployment.");
        const activeConversationId = conversationId;
        const token = await getAccessToken?.();
        const prepared: ChatDocumentAttachment[] = [];
        const attachmentUploadIds = new Map<string, string>();
        for (const draft of documents) {
            if (draft.attachment?.status === "ready") {
                prepared.push(draft.attachment);
                attachmentUploadIds.set(draft.attachment.id, draft.uploadId);
                continue;
            }
            if (draft.attachment?.status === "failed") {
                throw new Error(`${draft.file.name} could not be processed. Remove it and attach the file again.`);
            }
            updateDocument(draft.uploadId, { status: "uploading", error: undefined });
            try {
                const attachment = await uploadChatDocumentApi(
                    draft.file,
                    activeConversationId,
                    draft.uploadId,
                    agentId,
                    token
                );
                updateDocument(draft.uploadId, {
                    attachment,
                    status: attachment.status === "ready" ? "ready" : attachment.status === "failed" ? "failed" : "processing"
                });
                prepared.push(attachment);
                attachmentUploadIds.set(attachment.id, draft.uploadId);
            } catch (error) {
                const message = error instanceof Error ? error.message : "Document upload failed";
                updateDocument(draft.uploadId, { status: "failed", error: message });
                throw error;
            }
        }

        for (let attempt = 0; attempt < DOCUMENT_POLL_ATTEMPTS; attempt += 1) {
            if (conversationIdRef.current !== activeConversationId) throw new Error("The active conversation changed during document processing.");
            const latest = await listChatDocumentsApi(activeConversationId, token);
            const byId = new Map(latest.map(item => [item.id, item]));
            let allReady = true;
            const ready: ChatDocumentAttachment[] = [];
            for (const item of prepared) {
                const current = byId.get(item.id) || item;
                const uploadId = attachmentUploadIds.get(item.id);
                if (uploadId) {
                    updateDocument(uploadId, {
                        attachment: current,
                        status: current.status === "ready" ? "ready" : current.status === "failed" ? "failed" : "processing",
                        error: current.status === "failed" ? current.error_code || "Document processing failed" : undefined
                    });
                }
                if (current.status === "failed") {
                    throw new Error(`${current.filename} could not be processed (${current.error_code || "processing_failed"}).`);
                }
                if (current.status !== "ready") allReady = false;
                else ready.push(current);
            }
            if (allReady) return ready;
            await new Promise(resolve => window.setTimeout(resolve, DOCUMENT_POLL_INTERVAL_MS));
        }
        throw new Error("Document processing is taking longer than expected. You can leave the files attached and try Send again.");
    };

    const sendQuestion = async () => {
        if (
            disabled ||
            isPreparingDocuments ||
            isPreparingAudio ||
            (!question.trim() && attachments.length === 0 && documents.length === 0 && audioDrafts.length === 0 && selectedAudioIds.size === 0)
        ) {
            return;
        }
        setAttachmentError("");
        setIsPreparingDocuments(documents.length > 0);
        try {
            const readyDocuments = await prepareDocuments();
            const preparedAudio = conversationAudio.filter(item => selectedAudioIds.has(item.id));
            const typedQuestion = question.trim();
            const voicePromptParts: string[] = [];
            if (audioDrafts.length) {
                const handler = audioFileHandlerRef.current;
                if (!handler) throw new Error("Audio transcription is not ready. Save the Agent and try again.");
                setIsPreparingAudio(true);
                try {
                    for (const draft of audioDrafts) {
                        updateAudioDraft(draft.id, { status: "transcribing", error: undefined });
                        try {
                            const useAsPrompt = draft.source === "microphone" && !typedQuestion;
                            const result = await handler(draft.file, !useAsPrompt);
                            const transcript = result.text?.trim();
                            if (useAsPrompt) {
                                if (!transcript) {
                                    throw new Error("No speech was detected in the recording.");
                                }
                                voicePromptParts.push(transcript);
                            } else {
                                if (!result.attachment?.id) {
                                    throw new Error("Audio transcript was not saved to this conversation.");
                                }
                                preparedAudio.push(result.attachment);
                                setConversationAudio(items => [...items, result.attachment!]);
                                setSelectedAudioIds(ids => new Set([...ids, result.attachment!.id]));
                            }
                            setAudioDrafts(items => items.filter(item => item.id !== draft.id));
                        } catch (error) {
                            const message = error instanceof Error ? error.message : "Audio transcription failed";
                            updateAudioDraft(draft.id, { status: "failed", error: message });
                            throw error;
                        }
                    }
                } finally {
                    setIsPreparingAudio(false);
                }
            }
            const fallback = preparedAudio.length
                ? "Please analyze and summarize the attached audio."
                : readyDocuments.length
                  ? "Please analyze the attached document(s)."
                  : "Please analyze the attached image(s).";
            const effectiveQuestion = typedQuestion || voicePromptParts.join("\n").trim() || fallback;
            const sendResult = onSend(effectiveQuestion, attachments, readyDocuments, {
                evidenceMatrix,
                attachmentEvidenceScope
            }, preparedAudio);
            // Clear accepted text immediately. The request may continue
            // streaming for a long time, but the composer should already be
            // ready for the next turn.
            if (clearOnSend) setQuestion("");
            await sendResult;
            setAttachments([]);
            setDocuments([]);
            setAudioDrafts([]);
            setEvidenceMatrix(false);
        } catch (error) {
            if (conversationIdRef.current === conversationId) {
                setAttachmentError(error instanceof Error ? error.message : "Unable to prepare document attachments.");
            }
        } finally {
            setIsPreparingDocuments(false);
        }
    };

    const fileToAttachment = (file: File): Promise<ChatAttachmentInput> =>
        new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onerror = () => reject(new Error(`Unable to read ${file.name}`));
            reader.onload = () =>
                resolve({
                    id: crypto.randomUUID(),
                    kind: "image",
                    name: file.name || "clipboard-image",
                    mime_type: file.type,
                    size: file.size,
                    data_url: String(reader.result || "")
                });
            reader.readAsDataURL(file);
        });

    const addFiles = async (files: File[]) => {
        setAttachmentError("");
        const images = files.filter(file => ACCEPTED_IMAGE_TYPES.has(file.type));
        const documentFiles = files.filter(file => {
            const extension = file.name.split(".").pop()?.toLowerCase() || "";
            return ACCEPTED_DOCUMENT_EXTENSIONS.has(extension);
        });
        const audioFiles = files.filter(file => {
            const extension = file.name.split(".").pop()?.toLowerCase() || "";
            return ACCEPTED_AUDIO_TYPES.has(file.type) || ACCEPTED_AUDIO_EXTENSIONS.has(extension);
        });
        if (images.length + documentFiles.length + audioFiles.length !== files.length) {
            setAttachmentError("Supported files: PNG, JPEG, WebP, GIF, PDF, DOCX, PPTX, XLSX, TXT, CSV, Markdown, MP3, M4A, MP4, OGG, WAV, and WebM.");
            return;
        }
        if (conversationAudio.length + audioDrafts.length + audioFiles.length > 10) {
            setAttachmentError("A conversation can contain up to 10 audio files.");
            return;
        }
        if (audioFiles.length && !audioAvailable) {
            const message = "Audio is disabled for this Agent. Select an Audio Profile, save the draft, and try again.";
            setAttachmentError(message);
            return;
        }
        if (audioFiles.some(file => file.size > MAX_AUDIO_BYTES)) {
            const message = "Audio files must be 25 MB or smaller.";
            setAttachmentError(message);
            return;
        }
        if (documentFiles.length && !documentsAvailable) {
            setAttachmentError("Private document attachments are not enabled for this deployment.");
            return;
        }
        if (images.length && !imagesAvailable) {
            setAttachmentError(imageDisabledReason || "Image input is not available for this agent.");
            return;
        }
        if (attachments.length + images.length > MAX_IMAGE_COUNT) {
            setAttachmentError(`Attach up to ${MAX_IMAGE_COUNT} images per message.`);
            return;
        }
        if (images.some(file => file.size > MAX_IMAGE_BYTES)) {
            setAttachmentError("Each image must be 10 MB or smaller.");
            return;
        }
        const totalBytes = attachments.reduce((sum, item) => sum + item.size, 0) + images.reduce((sum, file) => sum + file.size, 0);
        if (totalBytes > MAX_TOTAL_BYTES) {
            setAttachmentError("Combined image size must be 20 MB or smaller.");
            return;
        }
        if (documents.length + documentFiles.length > MAX_DOCUMENT_COUNT) {
            setAttachmentError(`Attach up to ${MAX_DOCUMENT_COUNT} documents per message.`);
            return;
        }
        if (documentFiles.some(file => file.size > MAX_DOCUMENT_BYTES)) {
            setAttachmentError("Each document must be 25 MB or smaller.");
            return;
        }
        try {
            if (audioFiles.length) {
                setAudioDrafts(current => [
                    ...current,
                    ...audioFiles.map(file => ({ id: crypto.randomUUID(), file, source: "attachment" as const, status: "draft" as const }))
                ]);
            }
            const newAttachments = await Promise.all(images.map(fileToAttachment));
            setAttachments(current => [...current, ...newAttachments]);
            setDocuments(current => [
                ...current,
                ...documentFiles.map(file => ({ uploadId: crypto.randomUUID(), file, status: "draft" as const }))
            ]);
        } catch (error) {
            setAttachmentError(error instanceof Error ? error.message : "Unable to read attachment.");
        }
    };

    const handlePaste = (event: React.ClipboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
        // Rich clipboard payloads from Word and some browsers may include both
        // text and an image representation. Preserve the browser's normal text
        // paste in that case; image attachment handling is only for image-only
        // clipboard content.
        const clipboardTypes = Array.from(event.clipboardData.types);
        if (clipboardTypes.includes("text/plain") || clipboardTypes.includes("text/html")) {
            return;
        }

        const imageFiles = Array.from(event.clipboardData.items)
            .filter(item => item.kind === "file" && item.type.startsWith("image/"))
            .map(item => item.getAsFile())
            .filter((file): file is File => Boolean(file));
        if (imageFiles.length) {
            event.preventDefault();
            void addFiles(imageFiles);
        }
    };

    const handleDrop = (event: React.DragEvent<HTMLDivElement>) => {
        event.preventDefault();
        if (!disabled && !isPreparingDocuments && !disableRequiredAccessControl) void addFiles(Array.from(event.dataTransfer.files));
    };

    const onEnterPress = (ev: React.KeyboardEvent<Element>) => {
        if (isComposing) return;

        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            void sendQuestion();
        }
    };

    const handleCompositionStart = () => {
        setIsComposing(true);
    };
    const handleCompositionEnd = () => {
        setIsComposing(false);
    };

    const onQuestionChange = (_ev: React.FormEvent<HTMLInputElement | HTMLTextAreaElement>, newValue?: string) => {
        if (!newValue) {
            setQuestion("");
        } else if (newValue.length <= 1000) {
            setQuestion(newValue);
        }
    };

    const disableRequiredAccessControl = requireLogin && !loggedIn;
    const sendQuestionDisabled =
        (!isRunning && disabled) ||
        isPreparingDocuments ||
        isPreparingAudio ||
        (!isRunning && !question.trim() && attachments.length === 0 && documents.length === 0 && audioDrafts.length === 0 && selectedAudioIds.size === 0) ||
        disableRequiredAccessControl;
    const sendQuestionTooltip = disableRequiredAccessControl
        ? "Sign in to submit a question."
        : isRunning
          ? "Stop the current response"
        : disabled
          ? disabledReason || "Question submission is temporarily unavailable."
          : isPreparingAudio
            ? "Transcribing audio"
            : isPreparingDocuments
              ? "Preparing documents"
              : audioDrafts.some(item => item.status === "failed")
                ? "One or more audio files failed. Select Send to retry, or remove the failed file."
              : !question.trim() && attachments.length === 0 && documents.length === 0 && audioDrafts.length === 0 && selectedAudioIds.size === 0
                ? "Enter a question or attach a file."
                  : t("tooltips.submitQuestion");
    const attachmentControlDisabled =
        disabled || isPreparingDocuments || isPreparingAudio || disableRequiredAccessControl || (!documentsAvailable && !imagesAvailable && !audioAvailable);
    const attachmentTooltip = attachmentControlDisabled
        ? attachmentDisabledReason || imageDisabledReason || "Attachments are not available for this agent."
        : audioAvailable && (documentsAvailable || imagesAvailable)
          ? "Attach images, documents, or audio"
          : documentsAvailable && imagesAvailable
            ? "Attach images or documents"
          : documentsAvailable
            ? "Attach documents"
            : imagesAvailable
              ? "Attach images"
              : "Attach audio";

    if (disableRequiredAccessControl) {
        placeholder = "Please login to continue...";
    }

    return (
        <div
            className={styles.composer}
            onDragOver={event => event.preventDefault()}
            onDrop={handleDrop}
        >
            {attachments.length > 0 && (
                <div className={styles.attachmentList} aria-label="Image attachments">
                    {attachments.map(attachment => (
                        <div className={styles.attachmentPreview} key={attachment.id}>
                            <img src={attachment.data_url} alt={attachment.name} />
                            <span title={attachment.name}>{attachment.name}</span>
                            <Button
                                appearance="subtle"
                                size="small"
                                aria-label={`Remove ${attachment.name}`}
                                icon={<Dismiss16Regular />}
                                onClick={() => setAttachments(items => items.filter(item => item.id !== attachment.id))}
                            />
                        </div>
                    ))}
                </div>
            )}
            {documents.length > 0 && (
                <>
                    <div className={styles.documentList} aria-label="Document attachments">
                        {documents.map(document => (
                        <div className={styles.documentPreview} key={document.uploadId}>
                            <Document24Regular />
                            <div className={styles.documentDetails}>
                                <span title={document.file.name}>{document.file.name}</span>
                                <small>
                                    {document.status === "draft" && `${(document.file.size / 1024 / 1024).toFixed(1)} MB · Ready to upload`}
                                    {document.status === "uploading" && "Uploading…"}
                                    {document.status === "processing" && "Processing text…"}
                                    {document.status === "ready" && "Ready"}
                                    {document.status === "failed" && (document.error || "Failed")}
                                </small>
                            </div>
                            {(document.status === "uploading" || document.status === "processing") && <Spinner size="tiny" />}
                            <Button
                                appearance="subtle"
                                size="small"
                                aria-label={`Remove ${document.file.name}`}
                                disabled={document.status === "uploading" || document.status === "processing"}
                                icon={<Dismiss16Regular />}
                                onClick={() => {
                                    setDocuments(items => items.filter(item => item.uploadId !== document.uploadId));
                                    if (document.attachment?.id) {
                                        void getAccessToken?.().then(token =>
                                            deleteChatDocumentApi(document.attachment!.id, conversationId, token).catch(error =>
                                                setAttachmentError(error instanceof Error ? error.message : "Unable to remove document attachment.")
                                            )
                                        );
                                    }
                                }}
                            />
                        </div>
                        ))}
                    </div>
                    <div className={styles.evidenceControls}>
                        <Button
                            appearance={evidenceMatrix ? "primary" : "outline"}
                            disabled={disabled || isPreparingDocuments}
                            onClick={() => setEvidenceMatrix(value => !value)}
                        >
                            Evidence matrix
                        </Button>
                        {evidenceMatrix && (
                            <label className={styles.evidenceScopeLabel}>
                                Evidence from
                                <select
                                    aria-label="Evidence source scope"
                                    value={attachmentEvidenceScope}
                                    disabled={disabled || isPreparingDocuments}
                                    onChange={event =>
                                        setAttachmentEvidenceScope(event.target.value as EvidenceMatrixOptions["attachmentEvidenceScope"])
                                    }
                                >
                                    <option value="knowledge_only">Knowledge only (recommended)</option>
                                    <option value="uploaded_only">Attached files only</option>
                                    <option value="both">Attached files + Knowledge</option>
                                </select>
                            </label>
                        )}
                    </div>
                </>
            )}
            {(conversationAudio.length > 0 || audioDrafts.length > 0) && (
                <div className={styles.documentList} aria-label="Conversation audio attachments">
                    {conversationAudio.map(audio => {
                        const selected = selectedAudioIds.has(audio.id);
                        return (
                            <div className={styles.documentPreview} key={audio.id}>
                                <Button
                                    size="small"
                                    appearance={selected ? "primary" : "outline"}
                                    aria-label={`${selected ? "Exclude" : "Include"} ${audio.filename}`}
                                    onClick={() => setSelectedAudioIds(ids => {
                                        const next = new Set(ids);
                                        if (next.has(audio.id)) next.delete(audio.id);
                                        else next.add(audio.id);
                                        return next;
                                    })}
                                >
                                    {selected ? "Using" : "Use"}
                                </Button>
                                <div className={styles.documentDetails}>
                                    <span title={audio.filename}>{audio.filename}</span>
                                    <small>{audio.transcript_characters.toLocaleString()} transcript characters · Conversation audio</small>
                                </div>
                                <Button
                                    appearance="subtle"
                                    size="small"
                                    aria-label={`Remove ${audio.filename}`}
                                    icon={<Dismiss16Regular />}
                                    onClick={() => void (async () => {
                                        try {
                                            const token = await getAccessToken?.();
                                            if (!token) throw new Error("Authentication is required");
                                            await deleteAudioAttachmentApi(audio.id, conversationId, token);
                                            setConversationAudio(items => items.filter(item => item.id !== audio.id));
                                            setSelectedAudioIds(ids => {
                                                const next = new Set(ids);
                                                next.delete(audio.id);
                                                return next;
                                            });
                                        } catch (error) {
                                            setAttachmentError(error instanceof Error ? error.message : "Unable to remove conversation audio.");
                                        }
                                    })()}
                                />
                            </div>
                        );
                    })}
                    {audioDrafts.map(draft => (
                        <div className={styles.documentPreview} key={draft.id}>
                            <Document24Regular />
                            <div className={styles.documentDetails}>
                                <span title={draft.file.name}>{draft.file.name}</span>
                                <small>
                                    {draft.status === "draft" && `${draft.source === "microphone" ? "Recorded audio" : "Audio file"} · Ready to send`}
                                    {draft.status === "transcribing" && "Transcribing audio…"}
                                    {draft.status === "failed" && (draft.error || "Audio transcription failed")}
                                </small>
                            </div>
                            {draft.status === "transcribing" && <Spinner size="tiny" />}
                            <Button
                                appearance="subtle"
                                size="small"
                                aria-label={`Remove ${draft.file.name}`}
                                disabled={draft.status === "transcribing"}
                                icon={<Dismiss16Regular />}
                                onClick={() => {
                                    setAudioDrafts(items => items.filter(item => item.id !== draft.id));
                                    setAttachmentError("");
                                }}
                            />
                        </div>
                    ))}
                </div>
            )}
            {attachmentError && <div className={styles.attachmentError} role="alert">{attachmentError}</div>}
            <Stack horizontal className={styles.questionInputContainer} style={{ background: disableRequiredAccessControl ? "#f2f2f2" : "white" }}>
                <input
                    ref={fileInputRef}
                    className={styles.hiddenFileInput}
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/gif,.pdf,.docx,.pptx,.xlsx,.txt,.csv,.md,.mp3,.m4a,.mp4,.ogg,.wav,.webm,audio/mpeg,audio/mp4,audio/ogg,audio/wav,audio/webm"
                    multiple
                    onChange={event => {
                        void addFiles(Array.from(event.target.files || []));
                        event.target.value = "";
                    }}
                />
                <div className={styles.questionInputOptionsContainer}>
                    {(showAttachmentButton || audioAvailable) && (
                        <Tooltip content={attachmentTooltip} relationship="description">
                            <Button
                                size="large"
                                icon={<Attach24Regular />}
                                disabled={attachmentControlDisabled}
                                onClick={() => fileInputRef.current?.click()}
                            />
                        </Tooltip>
                    )}
                </div>
                <TextField
                    className={styles.questionInputTextArea}
                    disabled={disableRequiredAccessControl}
                    placeholder={placeholder}
                    multiline
                    resizable={false}
                    borderless
                    value={question}
                    onChange={onQuestionChange}
                    onKeyDown={onEnterPress}
                    onPaste={handlePaste}
                    onCompositionStart={handleCompositionStart}
                    onCompositionEnd={handleCompositionEnd}
                />
                <div className={styles.questionInputButtonsContainer}>
                    <Tooltip content={sendQuestionTooltip} relationship="label">
                        <Button
                            size="large"
                            icon={
                                isRunning
                                    ? <RecordStop24Filled primaryFill="rgba(225, 83, 13, 1)" />
                                    : isPreparingDocuments || isPreparingAudio
                                      ? <Spinner size="tiny" />
                                      : <Send28Filled primaryFill="rgba(225, 83, 13, 1)" />
                            }
                            disabled={sendQuestionDisabled}
                            onClick={() => isRunning ? onStop?.() : void sendQuestion()}
                        />
                    </Tooltip>
                </div>
                {showSpeechInput && <SpeechInput updateQuestion={setQuestion} />}
                <ManagedAudioInput
                    getAccessToken={getAccessToken}
                    agentId={agentId}
                    conversationId={conversationId}
                    scope={audioScope}
                    disabled={disableRequiredAccessControl}
                    onAvailabilityChange={setAudioAvailable}
                    registerAudioFileHandler={registerAudioFileHandler}
                    onRecordingReady={file => {
                        setAttachmentError("");
                        setAudioDrafts(items => [
                            ...items,
                            { id: crypto.randomUUID(), file, source: "microphone", status: "draft" }
                        ]);
                    }}
                />
            </Stack>
        </div>
    );
};
