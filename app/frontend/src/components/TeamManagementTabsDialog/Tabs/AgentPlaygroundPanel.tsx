import React, { useEffect, useMemo, useRef, useState } from "react";
import {
    Accordion,
    AccordionDetails,
    AccordionSummary,
    Alert,
    Box,
    Button,
    Checkbox,
    Chip,
    CircularProgress,
    Divider,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    FormControl,
    InputLabel,
    ListItemText,
    MenuItem,
    Paper,
    Select,
    Stack,
    Tab,
    Tabs,
    Tooltip,
    ToggleButton,
    ToggleButtonGroup,
    Typography
} from "@mui/material";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import RefreshIcon from "@mui/icons-material/Refresh";
import ScienceOutlinedIcon from "@mui/icons-material/ScienceOutlined";
import { MarkdownContent } from "../../MarkdownContent";
import { useMsal } from "@azure/msal-react";
import {
    Agent,
    AgentPlaygroundResponse,
    ChatAttachmentInput,
    ChatDocumentAttachment,
    Config,
    configApi,
    EvidenceMatrixOptions,
    PreparedAudioInput,
    EffectiveAccessResponse,
    getEffectiveAccess,
    deleteConversationAudioApi,
    runAgentPlaygroundApi
} from "../../../api";
import { getToken } from "../../../authConfig";
import { QuestionInput } from "../../QuestionInput/QuestionInput";

type PlaygroundMessage = {
    role: "user" | "assistant";
    content: string;
};

type PlaygroundRunInput = {
    question: string;
    attachments: ChatAttachmentInput[];
    documents: ChatDocumentAttachment[];
    evidenceOptions?: EvidenceMatrixOptions;
    audio?: PreparedAudioInput[];
};

type Props = {
    agent: Agent | null;
    teamId?: string;
    disabled?: boolean;
    disabledReason?: string;
    onPrepareRun: () => Promise<Agent>;
};

const SCOPE_OPTIONS = [
    { id: "global", label: "Company" },
    { id: "personal", label: "Personal" }
];

export function AgentPlaygroundPanel({ agent, teamId, disabled = false, disabledReason, onPrepareRun }: Props) {
    const { instance } = useMsal();
    const [messages, setMessages] = useState<PlaygroundMessage[]>([]);
    const [running, setRunning] = useState(false);
    const [status, setStatus] = useState("Private draft · not tested yet");
    const [error, setError] = useState("");
    const [lastResult, setLastResult] = useState<AgentPlaygroundResponse | null>(null);
    const [activeView, setActiveView] = useState<"chat" | "trace">("chat");
    const [access, setAccess] = useState<EffectiveAccessResponse | null>(null);
    const [selectedScopes, setSelectedScopes] = useState<string[]>(["global"]);
    const [selectedDataGroupIds, setSelectedDataGroupIds] = useState<string[]>([]);
    const [executionMode, setExecutionMode] = useState<"test" | "live">("test");
    const [livePermission, setLivePermission] = useState<"ask" | "full_access">("ask");
    const [pendingLiveRun, setPendingLiveRun] = useState<PlaygroundRunInput | null>(null);
    const pendingLiveDecisionRef = useRef<{ resolve: () => void; reject: (reason: Error) => void } | null>(null);
    const [appConfig, setAppConfig] = useState<Config | null>(null);
    const [conversationId, setConversationId] = useState(() => crypto.randomUUID());
    const conversationEndRef = useRef<HTMLDivElement | null>(null);

    const isDraft = agent?.lifecycle_status === "draft";
    const isAgentManagedKnowledge = agent?.config?.knowledge_scope_mode === "agent_managed";
    const usesAgenticMode = appConfig?.agentModePolicy === "agentic"
        || (appConfig?.agentModePolicy === "per_agent" && agent?.config?.agent_mode === "agentic");
    const selectedProfileId = agent?.config?.llm_profile_id ?? "system";
    const selectedProfile = appConfig?.llmProfiles.find(profile => profile.id === selectedProfileId);
    const modelSupportsVision = selectedProfile?.supportsVision
        ?? (selectedProfileId === "system" && appConfig?.showGPT4VOptions === true);
    const imageInputEnabled = agent?.config?.image_input_enabled === true;
    const documentInputEnabled = agent?.config?.document_attachments_enabled !== false;
    const imagesAvailable = imageInputEnabled && modelSupportsVision && !usesAgenticMode;
    const documentsAvailable = documentInputEnabled && appConfig?.chatDocumentAttachmentsEnabled === true;
    const showAttachmentButton = imageInputEnabled || documentInputEnabled;
    const imageDisabledReason = !imageInputEnabled
        ? "Image input is disabled in Agent configuration."
        : !modelSupportsVision
          ? "The selected LLM Profile is not marked as vision-capable."
          : usesAgenticMode
            ? "Image attachments are not supported by Agentic mode yet."
            : undefined;
    const attachmentDisabledReason = documentInputEnabled && !appConfig?.chatDocumentAttachmentsEnabled
        ? "Private document attachment storage is not configured for this deployment."
        : imageDisabledReason;

    useEffect(() => {
        setMessages([]);
        setLastResult(null);
        setActiveView("chat");
        setError("");
        setExecutionMode("test");
        setLivePermission("ask");
        setPendingLiveRun(null);
        pendingLiveDecisionRef.current?.reject(new Error("Live Run was cancelled because the Agent changed."));
        pendingLiveDecisionRef.current = null;
        setConversationId(crypto.randomUUID());
        setStatus(isDraft ? "Private draft · not tested yet" : "Playground requires a private draft");
    }, [agent?._id, isDraft]);

    useEffect(() => {
        configApi()
            .then(setAppConfig)
            .catch(reason => setError(reason instanceof Error ? reason.message : "Unable to load attachment capabilities"));
    }, []);

    useEffect(() => {
        if (!teamId || !agent?._id || !isDraft) {
            setAccess(null);
            return;
        }
        let cancelled = false;
        getToken(instance)
            .then(token => token ? getEffectiveAccess(teamId, token, agent._id) : null)
            .then(result => {
                if (!cancelled && result) {
                    setAccess(result);
                    if (isAgentManagedKnowledge) {
                        setSelectedDataGroupIds(result.selected_data_group_ids);
                    }
                }
            })
            .catch(reason => {
                if (!cancelled) setError(reason instanceof Error ? reason.message : "Unable to load Playground data access");
            });
        return () => {
            cancelled = true;
        };
    }, [agent?._id, instance, isAgentManagedKnowledge, isDraft, teamId]);

    useEffect(() => {
        conversationEndRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, [messages, running]);

    const selectedGroupNames = useMemo(() => {
        const names = new Map((access?.data_groups ?? []).map(group => [group._id, group.name]));
        return selectedDataGroupIds.map(id => names.get(id) ?? id);
    }, [access, selectedDataGroupIds]);

    const enabledMessageInputs = useMemo(() => {
        const values: Array<{ id: string; label: string; available: boolean; unavailableReason?: string }> = [];
        if (agent?.config?.document_attachments_enabled !== false) {
            values.push({
                id: "document_attachments",
                label: "Document files",
                available: appConfig?.chatDocumentAttachmentsEnabled === true,
                unavailableReason: "storage unavailable"
            });
        }
        if (agent?.config?.image_input_enabled === true) {
            values.push({
                id: "image_input",
                label: "Images",
                available: imagesAvailable,
                unavailableReason: usesAgenticMode ? "not supported in Agentic mode" : "model does not support vision"
            });
        }
        if ((agent?.config?.audio_profile_id ?? "disabled") !== "disabled") {
            values.push({ id: "audio_input", label: "Audio", available: true });
        }
        return values;
    }, [agent?.config?.audio_profile_id, agent?.config?.document_attachments_enabled, agent?.config?.image_input_enabled, appConfig?.chatDocumentAttachmentsEnabled, imagesAvailable, usesAgenticMode]);

    const availableIntegrations = useMemo(() => {
        const settings = agent?.config?.tool_settings;
        if (!settings) return [];
        const values: Array<{ id: string; label: string; access: "Read" | "Read/Write" | "Render" }> = [];
        if (settings.knowledge_search !== "disabled") values.push({ id: "knowledge", label: "Knowledge", access: "Read" });
        if (settings.external_database) values.push({ id: "database", label: "Database", access: "Read" });
        if (settings.rest_integrations) values.push({ id: "external_api", label: "REST API", access: "Read/Write" });
        if (settings.mail) values.push({ id: "mail", label: "Mail", access: "Read/Write" });
        if (settings.business_documents) values.push({ id: "documents", label: "Business document Integration", access: "Read/Write" });
        if (settings.messaging) values.push({ id: "messaging", label: "Messaging", access: "Read/Write" });
        if (settings.mcp) values.push({ id: "mcp", label: "MCP", access: "Read/Write" });
        if (settings.web_search) values.push({ id: "web_search", label: "Web search", access: "Read" });
        return values;
    }, [agent?.config?.tool_settings]);

    const integrationLabel = (source: string) => ({
        rag: "Knowledge",
        database: "Database",
        external_api: "REST API",
        mail: "Mail",
        documents: "Business documents",
        messaging: "Messaging",
        mcp: "MCP",
        web_search: "Web search",
        chart: "Chart"
    }[source] ?? source);

    const usedIntegrations = useMemo(() => Array.from(new Set(
        (lastResult?.diagnostics.tools ?? []).map(tool => integrationLabel(tool.source))
    )), [lastResult]);

    const restart = async () => {
        try {
            const token = await getToken(instance);
            if (token) await deleteConversationAudioApi(conversationId, token);
        } catch (reason) {
            setError(reason instanceof Error ? reason.message : "Unable to clear Playground audio");
            return;
        }
        setMessages([]);
        setLastResult(null);
        setActiveView("chat");
        setError("");
        setExecutionMode("test");
        setLivePermission("ask");
        setPendingLiveRun(null);
        pendingLiveDecisionRef.current?.reject(new Error("Live Run was cancelled by Restart."));
        pendingLiveDecisionRef.current = null;
        setConversationId(crypto.randomUUID());
        setStatus("Private draft · conversation cleared");
    };

    const executeRun = async (
        question: string,
        attachments: ChatAttachmentInput[] = [],
        documents: ChatDocumentAttachment[] = [],
        evidenceOptions?: EvidenceMatrixOptions,
        audio?: PreparedAudioInput[],
        approvalConfirmation?: string
    ) => {
        if (!teamId || !isDraft || disabled || running) return;
        setError("");
        setRunning(true);
        setStatus("Saving draft before test…");
        const pendingMessages: PlaygroundMessage[] = [...messages, { role: "user", content: question }];
        setMessages(pendingMessages);
        try {
            const savedAgent = await onPrepareRun();
            if (savedAgent.lifecycle_status !== "draft") {
                throw new Error("Playground requires a private Agent draft");
            }
            setStatus(`Draft saved · running ${executionMode}${executionMode === "live" ? ` · ${livePermission === "ask" ? "Ask" : "Full access"}` : ""}…`);
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication is required");
            const result = await runAgentPlaygroundApi(
                teamId,
                savedAgent._id,
                pendingMessages,
                selectedScopes,
                selectedDataGroupIds,
                executionMode,
                livePermission,
                token,
                {
                    conversationId,
                    attachments,
                    documents,
                    audioAttachmentIds: audio?.map(item => item.id),
                    evidenceMatrix: evidenceOptions?.evidenceMatrix,
                    attachmentEvidenceScope: evidenceOptions?.attachmentEvidenceScope,
                    approvalConfirmation
                }
            );
            setMessages(previous => [...previous, { role: "assistant", content: result.answer }]);
            setLastResult(result);
            if ((result.diagnostics.steps ?? []).some(step => step.status === "error" || step.status === "blocked")) {
                setActiveView("trace");
            }
            setStatus(`Draft saved · ${result.diagnostics.execution_mode}${result.diagnostics.execution_mode === "live" ? ` · ${result.diagnostics.live_permission === "ask" ? "Ask" : "Full access"}` : ""} · ${result.diagnostics.agent_mode}`);
        } catch (reason) {
            const diagnostics = reason instanceof Error
                ? (reason as Error & { diagnostics?: AgentPlaygroundResponse["diagnostics"] }).diagnostics
                : undefined;
            if (diagnostics) {
                setLastResult({ answer: "", citations: [], diagnostics });
                setActiveView("trace");
            }
            setError(reason instanceof Error ? reason.message : "Playground run failed");
            setStatus("Draft test failed");
        } finally {
            setRunning(false);
        }
    };

    const run = async (
        question: string,
        attachments: ChatAttachmentInput[] = [],
        documents: ChatDocumentAttachment[] = [],
        evidenceOptions?: EvidenceMatrixOptions,
        audio?: PreparedAudioInput[]
    ) => {
        if (executionMode === "live" && livePermission === "ask") {
            return await new Promise<void>((resolve, reject) => {
                pendingLiveDecisionRef.current = { resolve, reject };
                setPendingLiveRun({ question, attachments, documents, evidenceOptions, audio });
            });
        }
        await executeRun(question, attachments, documents, evidenceOptions, audio);
    };

    const approvePendingLiveRun = async () => {
        const pending = pendingLiveRun;
        if (!pending) return;
        const decision = pendingLiveDecisionRef.current;
        setPendingLiveRun(null);
        pendingLiveDecisionRef.current = null;
        await executeRun(
            pending.question,
            pending.attachments,
            pending.documents,
            pending.evidenceOptions,
            pending.audio,
            "ALLOW THIS LIVE RUN"
        );
        decision?.resolve();
    };

    const cancelPendingLiveRun = () => {
        const decision = pendingLiveDecisionRef.current;
        pendingLiveDecisionRef.current = null;
        setPendingLiveRun(null);
        decision?.reject(new Error("Live Run was not approved. Your message and attachments were kept."));
    };

    return (
        <Paper
            variant="outlined"
            sx={{
                display: "flex",
                flexDirection: "column",
                height: { xs: "auto", md: "100%" },
                minHeight: { xs: 560, md: 0 },
                maxHeight: { md: "100%" },
                overflow: "hidden",
                bgcolor: "background.default"
            }}
        >
            <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={2} px={2} py={1.5} bgcolor="background.paper">
                <Box minWidth={0}>
                    <Stack direction="row" alignItems="center" spacing={1}>
                        <ScienceOutlinedIcon color="primary" fontSize="small" />
                        <Typography fontWeight={700}>Playground</Typography>
                        <Chip
                            label={executionMode === "live" ? `Live · ${livePermission === "ask" ? "Ask" : "Full access"}` : "Test"}
                            color={executionMode === "live" ? "warning" : "success"}
                            variant="outlined"
                            size="small"
                        />
                    </Stack>
                    <Typography variant="caption" color="text.secondary" noWrap>{status}</Typography>
                </Box>
                <Tooltip title="Clear only this test conversation">
                    <span>
                        <Button size="small" startIcon={<RefreshIcon />} disabled={running || messages.length === 0} onClick={() => void restart()}>
                            Restart
                        </Button>
                    </span>
                </Tooltip>
            </Stack>
            <Divider />

            {!agent && <Alert severity="info" sx={{ m: 2 }}>Enter an Agent name, then open Playground to create its private draft.</Alert>}
            {agent && !isDraft && <Alert severity="info" sx={{ m: 2 }}>Phase 1 Playground tests private drafts only. Active Agent revision testing will be added separately so live configuration is never overwritten.</Alert>}
            {isDraft && (
                <>
                    <Accordion disableGutters elevation={0} square>
                        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                            <Box>
                                <Typography variant="subtitle2">Test data access</Typography>
                                <Typography variant="caption" color="text.secondary">
                                    {selectedScopes.length + selectedDataGroupIds.length} scope(s) selected
                                </Typography>
                            </Box>
                        </AccordionSummary>
                        <AccordionDetails>
                            <Stack spacing={1.5}>
                                <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                                    {SCOPE_OPTIONS.map(scope => {
                                        const selected = selectedScopes.includes(scope.id);
                                        return (
                                            <Chip
                                                key={scope.id}
                                                clickable
                                                color={selected ? "primary" : "default"}
                                                variant={selected ? "filled" : "outlined"}
                                                label={scope.label}
                                                onClick={() => setSelectedScopes(previous => selected ? previous.filter(item => item !== scope.id) : [...previous, scope.id])}
                                            />
                                        );
                                    })}
                                </Stack>
                                <FormControl fullWidth size="small">
                                    <InputLabel>Data Groups</InputLabel>
                                    <Select
                                        multiple
                                        label="Data Groups"
                                        disabled={isAgentManagedKnowledge}
                                        value={selectedDataGroupIds}
                                        onChange={event => setSelectedDataGroupIds(event.target.value as string[])}
                                        renderValue={() => selectedGroupNames.join(", ") || "None"}
                                    >
                                        {(access?.data_groups ?? []).map(group => (
                                            <MenuItem key={group._id} value={group._id}>
                                                <Checkbox checked={selectedDataGroupIds.includes(group._id)} />
                                                <ListItemText primary={group.name} secondary={group.access_mode === "team" ? "Entire team" : "Selected users"} />
                                            </MenuItem>
                                        ))}
                                    </Select>
                                </FormControl>
                                {isAgentManagedKnowledge && (
                                    <Alert severity="info">
                                        These Data Groups are managed by the Agent and cannot be changed in Playground. Your own access permission is still required.
                                    </Alert>
                                )}
                                {selectedScopes.length === 0 && selectedDataGroupIds.length === 0 && (
                                    <Alert severity="warning">Select at least one Knowledge scope before testing retrieval.</Alert>
                                )}
                            </Stack>
                        </AccordionDetails>
                    </Accordion>
                    <Divider />

                    <Box px={2} py={1.25} bgcolor="background.paper">
                        <Stack spacing={1}>
                            <Stack direction={{ xs: "column", sm: "row" }} alignItems={{ sm: "center" }} justifyContent="space-between" spacing={1}>
                                <Box>
                                    <Typography variant="subtitle2">Integration execution</Typography>
                                    <Typography variant="caption" color="text.secondary">
                                        Test simulates supported writes. Live can make real changes through configured Integrations.
                                    </Typography>
                                </Box>
                                <ToggleButtonGroup
                                    exclusive
                                    size="small"
                                    value={executionMode}
                                    disabled={running}
                                    onChange={(_event, value: "test" | "live" | null) => value && setExecutionMode(value)}
                                    aria-label="Playground Integration execution mode"
                                >
                                    <ToggleButton value="test">Test</ToggleButton>
                                    <ToggleButton value="live" color="warning">Live</ToggleButton>
                                </ToggleButtonGroup>
                            </Stack>
                            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap alignItems="center">
                                <Typography variant="caption" color="text.secondary">Message inputs:</Typography>
                                {enabledMessageInputs.length
                                    ? enabledMessageInputs.map(item => (
                                        <Chip
                                            key={item.id}
                                            size="small"
                                            color={item.available ? "default" : "warning"}
                                            variant="outlined"
                                            label={`${item.label}${item.available ? "" : ` · ${item.unavailableReason}`}`}
                                        />
                                    ))
                                    : <Typography variant="caption" color="text.secondary">Text only</Typography>}
                            </Stack>
                            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap alignItems="center">
                                <Typography variant="caption" color="text.secondary">Integration capabilities:</Typography>
                                {availableIntegrations.length
                                    ? availableIntegrations.map(item => <Chip key={item.id} size="small" variant="outlined" label={`${item.label} · ${item.access}`} />)
                                    : <Typography variant="caption" color="text.secondary">No Integration capability enabled</Typography>}
                            </Stack>
                            {executionMode === "test" && (
                                <Alert severity="info">
                                    Mail Send is simulated after normal validation. Other write Integrations remain blocked until they have a governed simulator; read tools run against their configured sources.
                                </Alert>
                            )}
                            {executionMode === "live" && (
                                <>
                                    <Stack direction={{ xs: "column", sm: "row" }} alignItems={{ sm: "center" }} justifyContent="space-between" spacing={1}>
                                        <Box>
                                            <Typography variant="subtitle2">Live permission</Typography>
                                            <Typography variant="caption" color="text.secondary">
                                                Ask confirms every Run and allows one write. Full access allows multiple writes during this Playground Run.
                                            </Typography>
                                        </Box>
                                        <ToggleButtonGroup
                                            exclusive
                                            size="small"
                                            value={livePermission}
                                            disabled={running}
                                            onChange={(_event, value: "ask" | "full_access" | null) => value && setLivePermission(value)}
                                            aria-label="Playground live permission"
                                        >
                                            <ToggleButton value="ask">Ask</ToggleButton>
                                            <ToggleButton value="full_access" color="warning">Full access</ToggleButton>
                                        </ToggleButtonGroup>
                                    </Stack>
                                    <Alert severity="warning">
                                        {livePermission === "ask"
                                            ? "Before each Run, InsightSphere asks for confirmation. The approved Run can perform at most one real write action."
                                            : "This Run may perform multiple real write actions through configured Integrations without another prompt. Agent, Team, Tool and Guardrail policies still apply."}
                                    </Alert>
                                </>
                            )}
                        </Stack>
                    </Box>
                    <Divider />

                    <Tabs
                        value={activeView}
                        onChange={(_event, value: "chat" | "trace") => setActiveView(value)}
                        sx={{ px: 2, minHeight: 42, bgcolor: "background.paper" }}
                    >
                        <Tab value="chat" label="Chat" sx={{ minHeight: 42, textTransform: "none" }} />
                        <Tab
                            value="trace"
                            label={lastResult ? `Trace (${lastResult.diagnostics.steps?.length ?? 0})` : "Trace"}
                            sx={{ minHeight: 42, textTransform: "none" }}
                        />
                    </Tabs>
                    <Divider />

                    {activeView === "chat" && <Box sx={{ flex: 1, minHeight: 0, overflowY: "auto", p: 2 }}>
                        {messages.length === 0 && (
                            <Stack alignItems="center" justifyContent="center" textAlign="center" minHeight={260} spacing={1} color="text.secondary">
                                <ScienceOutlinedIcon sx={{ fontSize: 40, opacity: 0.55 }} />
                                <Typography fontWeight={600} color="text.primary">Test before activation</Typography>
                                <Typography variant="body2" maxWidth={420}>
                                    Playground saves the private draft before each Run and uses the real model, Knowledge, Integration, Guardrail, quota and audit policies. Test simulates supported writes; Live follows Ask or Full access permission.
                                </Typography>
                            </Stack>
                        )}
                        <Stack spacing={1.5}>
                            {messages.map((message, index) => (
                                <Box
                                    key={`${message.role}-${index}`}
                                    sx={{
                                        alignSelf: message.role === "user" ? "flex-end" : "stretch",
                                        ml: message.role === "user" ? 6 : 0,
                                        mr: message.role === "assistant" ? 4 : 0,
                                        px: 1.5,
                                        py: 1.25,
                                        borderRadius: 2,
                                        bgcolor: message.role === "user" ? "primary.main" : "background.paper",
                                        color: message.role === "user" ? "primary.contrastText" : "text.primary",
                                        border: message.role === "assistant" ? "1px solid" : "none",
                                        borderColor: "divider",
                                        overflowWrap: "anywhere"
                                    }}
                                >
                                    {message.role === "assistant" ? (
                                        <MarkdownContent>{message.content}</MarkdownContent>
                                    ) : (
                                        <Typography variant="body2" sx={{ whiteSpace: "pre-wrap" }}>{message.content}</Typography>
                                    )}
                                </Box>
                            ))}
                            {running && <Stack direction="row" alignItems="center" spacing={1} color="text.secondary"><CircularProgress size={16} /><Typography variant="body2">Running Agent…</Typography></Stack>}
                            <div ref={conversationEndRef} />
                        </Stack>
                    </Box>}

                    {activeView === "trace" && (
                        <Box sx={{ flex: 1, minHeight: 0, overflowY: "auto", p: 2 }}>
                            {!lastResult ? (
                                <Stack alignItems="center" justifyContent="center" textAlign="center" minHeight={260} spacing={1} color="text.secondary">
                                    <ScienceOutlinedIcon sx={{ fontSize: 40, opacity: 0.55 }} />
                                    <Typography fontWeight={600} color="text.primary">Run the Agent to inspect its flow</Typography>
                                    <Typography variant="body2" maxWidth={440}>Trace shows safe execution summaries, timing and routing. It never displays hidden reasoning, raw prompts or tool data.</Typography>
                                </Stack>
                            ) : (
                                <Stack spacing={2}>
                                    <Paper variant="outlined" sx={{ p: 1.5 }}>
                                        <Stack spacing={1}>
                                            <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1}>
                                                <Typography variant="subtitle2">Configuration snapshot</Typography>
                                                <Typography variant="caption" color="text.secondary">Prompt rev {lastResult.diagnostics.configuration.prompt_revision}</Typography>
                                            </Stack>
                                            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
                                                <Chip size="small" label={`${lastResult.diagnostics.configuration.model} · ${lastResult.diagnostics.configuration.route_type}`} />
                                                <Chip size="small" label={`Temperature ${lastResult.diagnostics.configuration.temperature}`} />
                                                <Chip size="small" label={`Max tokens ${lastResult.diagnostics.configuration.max_tokens}`} />
                                                <Chip size="small" label={`Knowledge ${lastResult.diagnostics.configuration.knowledge_search}`} />
                                                <Chip size="small" label={`${lastResult.diagnostics.configuration.selected_scopes.length + lastResult.diagnostics.configuration.data_group_count} data scope(s)`} />
                                            </Stack>
                                        </Stack>
                                    </Paper>

                                    <Box>
                                        {(lastResult.diagnostics.steps ?? []).map((step, index, allSteps) => {
                                            const color = step.status === "success" ? "success.main" : step.status === "info" ? "info.main" : step.status === "blocked" ? "warning.main" : "error.main";
                                            return (
                                                <Stack key={`${step.kind}-${step.label}-${index}`} direction="row" spacing={1.5} alignItems="stretch">
                                                    <Stack alignItems="center" sx={{ width: 20, flexShrink: 0 }}>
                                                        <Box sx={{ width: 12, height: 12, mt: 1.75, borderRadius: "50%", bgcolor: color, boxShadow: theme => `0 0 0 3px ${theme.palette.background.default}` }} />
                                                        {index < allSteps.length - 1 && <Box sx={{ width: 2, flex: 1, minHeight: 20, bgcolor: "divider" }} />}
                                                    </Stack>
                                                    <Paper variant="outlined" sx={{ p: 1.25, mb: 1.25, flex: 1, minWidth: 0 }}>
                                                        <Stack direction="row" justifyContent="space-between" alignItems="flex-start" spacing={1}>
                                                            <Box minWidth={0}>
                                                                <Typography variant="subtitle2" sx={{ overflowWrap: "anywhere" }}>{step.label}</Typography>
                                                                {step.summary && <Typography variant="caption" color="text.secondary">{step.summary}</Typography>}
                                                            </Box>
                                                            <Stack direction="row" spacing={0.5} alignItems="center">
                                                                {step.duration_ms !== undefined && <Typography variant="caption" color="text.secondary">{Math.round(step.duration_ms)} ms</Typography>}
                                                                <Chip size="small" variant="outlined" color={step.status === "success" ? "success" : step.status === "blocked" ? "warning" : step.status === "error" ? "error" : "info"} label={step.status} />
                                                            </Stack>
                                                        </Stack>
                                                        {step.details && (
                                                            <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap mt={1}>
                                                                {step.details.iteration !== undefined && <Chip size="small" label={`Iteration ${step.details.iteration}`} />}
                                                                {step.details.source && <Chip size="small" label={`Source ${step.details.source.split(":", 1)[0]}`} />}
                                                                {step.details.risk_level && <Chip size="small" label={`Risk ${step.details.risk_level}`} />}
                                                                {step.details.error_code && <Chip size="small" color="error" variant="outlined" label={step.details.error_code} />}
                                                                {step.details.http_status !== undefined && step.details.http_status !== null && <Chip size="small" color="error" variant="outlined" label={`HTTP ${step.details.http_status}`} />}
                                                                {step.details.correlation_ids && Object.entries(step.details.correlation_ids).map(([name, value]) => <Chip key={name} size="small" variant="outlined" label={`${name}: ${value}`} />)}
                                                                {step.details.requested_tools?.map(tool => <Chip key={tool} size="small" variant="outlined" label={`Calls ${tool}`} />)}
                                                                {step.details.argument_keys && step.details.argument_keys.length > 0 && <Chip size="small" variant="outlined" label={`Inputs: ${step.details.argument_keys.join(", ")}`} />}
                                                                {step.details.token_usage && <Chip size="small" variant="outlined" label={`${step.details.token_usage.total_tokens} tokens`} />}
                                                            </Stack>
                                                        )}
                                                    </Paper>
                                                </Stack>
                                            );
                                        })}
                                    </Box>
                                    <Typography variant="caption" color="text.secondary">Run ID: {lastResult.diagnostics.run_id}</Typography>
                                </Stack>
                            )}
                        </Box>
                    )}

                    {error && <Alert severity="error" sx={{ mx: 2, mb: 1 }}>{error}</Alert>}

                    {lastResult && activeView === "chat" && (
                        <Box px={2} pb={1}>
                            <Accordion disableGutters elevation={0} variant="outlined">
                                <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                    <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                                        <Typography variant="subtitle2">Run diagnostics</Typography>
                                        <Chip size="small" label={`${Math.round(lastResult.diagnostics.duration_ms)} ms`} />
                                        <Chip size="small" label={`${lastResult.diagnostics.token_usage.total_tokens} tokens`} />
                                        <Chip size="small" label={`${lastResult.diagnostics.tools.length} tools`} />
                                    </Stack>
                                </AccordionSummary>
                                <AccordionDetails>
                                    <Stack spacing={1}>
                                        <Typography variant="body2">Agent mode: {lastResult.diagnostics.agent_mode} · Model: {lastResult.diagnostics.model} · Route: {lastResult.diagnostics.route_type}</Typography>
                                        <Typography variant="body2">
                                            Execution: {lastResult.diagnostics.execution_mode === "live" ? `Live · ${lastResult.diagnostics.live_permission === "ask" ? "Ask" : "Full access"}` : "Test"}
                                        </Typography>
                                        {usedIntegrations.length > 0 && (
                                            <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
                                                <Typography variant="caption" color="text.secondary" alignSelf="center">Used in this Run:</Typography>
                                                {usedIntegrations.map(value => <Chip key={value} size="small" color="info" variant="outlined" label={value} />)}
                                            </Stack>
                                        )}
                                        <Typography variant="caption" color="text.secondary">Run ID: {lastResult.diagnostics.run_id}</Typography>
                                        {lastResult.diagnostics.knowledge_boundary && <Alert severity="info">Knowledge Agent testing covers Prompt, model and Knowledge retrieval. Integrations are not available in this mode.</Alert>}
                                        {lastResult.diagnostics.tools.map((tool, index) => (
                                            <Stack key={`${tool.name}-${index}`} direction="row" justifyContent="space-between" spacing={1}>
                                                <Typography variant="body2">{tool.name} · {tool.source}</Typography>
                                                <Chip size="small" color={tool.status === "success" ? "success" : tool.status === "blocked" ? "warning" : "error"} label={tool.status} />
                                            </Stack>
                                        ))}
                                        {lastResult.citations.length > 0 && <Typography variant="subtitle2" pt={1}>Citations</Typography>}
                                        {lastResult.citations.map((citation, index) => <Typography key={index} variant="caption" sx={{ overflowWrap: "anywhere" }}>{citation}</Typography>)}
                                    </Stack>
                                </AccordionDetails>
                            </Accordion>
                        </Box>
                    )}

                    <Divider />
                    <Box p={1.5} bgcolor="background.paper" sx={{ flexShrink: 0 }}>
                        <QuestionInput
                            key={conversationId}
                            clearOnSend
                            placeholder="Ask the draft Agent…"
                            disabled={disabled || running}
                            disabledReason={running ? "The Agent is processing the current question." : disabledReason}
                            onSend={run}
                            conversationId={conversationId}
                            audioScope="playground"
                            agentId={agent._id}
                            documentsAvailable={documentsAvailable}
                            getAccessToken={() => getToken(instance)}
                            imagesAvailable={imagesAvailable}
                            imageDisabledReason={imageDisabledReason}
                            showAttachmentButton={showAttachmentButton}
                            attachmentDisabledReason={attachmentDisabledReason}
                        />
                    </Box>
                </>
            )}
            <Dialog open={Boolean(pendingLiveRun)} onClose={cancelPendingLiveRun} maxWidth="sm" fullWidth>
                <DialogTitle>Allow this Live Run?</DialogTitle>
                <DialogContent dividers>
                    <Stack spacing={2}>
                        <Alert severity="warning">
                            This Agent may perform one real write action through its configured Integrations. Read actions may also contact live systems.
                        </Alert>
                        <Box>
                            <Typography variant="subtitle2">Enabled Integration capabilities</Typography>
                            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap mt={1}>
                                {availableIntegrations.map(item => <Chip key={item.id} size="small" variant="outlined" label={`${item.label} · ${item.access}`} />)}
                            </Stack>
                        </Box>
                        <Typography variant="body2" color="text.secondary">
                            Agent, Team, Tool and Guardrail policies remain enforced. Tool arguments and outputs are not displayed in this confirmation.
                        </Typography>
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button onClick={cancelPendingLiveRun}>Cancel</Button>
                    <Button variant="contained" color="warning" onClick={() => void approvePendingLiveRun()}>Allow this Run</Button>
                </DialogActions>
            </Dialog>
        </Paper>
    );
}
