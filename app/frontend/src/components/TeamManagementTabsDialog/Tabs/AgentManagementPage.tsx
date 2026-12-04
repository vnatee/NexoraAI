import React, { useEffect, useMemo, useState } from "react";
import {
    Alert,
    Accordion,
    AccordionDetails,
    AccordionSummary,
    Avatar,
    Box,
    Typography,
    Divider,
    Paper,
    Stack,
    Button,
    IconButton,
    Dialog,
    DialogTitle,
    DialogContent,
    DialogActions,
    FormControl,
    InputLabel,
    InputAdornment,
    TextField,
    Chip,
    Skeleton,
    Switch,
    FormControlLabel,
    CircularProgress,
    Menu,
    MenuItem,
    Select,
    Tab,
    Tabs,
    Tooltip,
    Checkbox,
    ListItemText
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/Delete";
import VisibilityIcon from "@mui/icons-material/Visibility";
import EditIcon from "@mui/icons-material/Edit";
import PublishIcon from "@mui/icons-material/Publish";
import MoreHorizIcon from "@mui/icons-material/MoreHoriz";
import OpenInFullIcon from "@mui/icons-material/OpenInFull";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import { useMsal } from "@azure/msal-react";
import {
    Agent,
    AgentConfig,
    activate_agent_draft,
    begin_agent_revision,
    BindingInput,
    configApi,
    create_agent,
    DatabaseConnection,
    delete_agent,
    edit_agent,
    get_agent_by_team,
    Integration,
    Prompt,
    Team,
    TeamProfile,
    DatabaseBindingData,
    MailBindingData,
    MailEmailConfig,
    BusinessDocumentBindingData,
    BusinessDocumentConnection,
    ChartBindingData,
    ManagedMCPServer,
    LLMProfile,
    MessagingConnection,
    MessagingBindingData,
    IntegrationConnectionSummary,
    ContextGuardrailRule,
    DataGroupDisplay,
    compileGuardrailRule,
    get_audio_options,
    publish_agent_revision
} from "../../../api";
import { getToken } from "../../../authConfig";
import { useNotification } from "../../../utill/NotificationProvider";
import { AgentBindingDialog } from "../dialog/AgentBindingDialog";
import { DatabaseBindingDialog, DatabaseBindingInput } from "../dialog/DatabaseBindingDialog";
import { MailBindingDialog, MailBindingInput } from "../dialog/MailBindingDialog";
import { BusinessDocumentBindingDialog } from "../dialog/BusinessDocumentBindingDialog";
import { MessagingBindingDialog } from "../dialog/MessagingBindingDialog";
import { ChartBindingDialog, ChartBindingInput } from "../dialog/ChartBindingDialog";
import { getIntegrationIcon } from "../utils/integrationIcons";
import { AgentPlaygroundPanel } from "./AgentPlaygroundPanel";
import {
    delete_agent_binding_by_id,
    get_agent_bindings_by_agent,
    get_db_connections,
    get_integrations_by_team,
    insert_agent_binding,
    insert_database_binding,
    toggle_agent_binding_by_id,
    get_database_bindings_by_agent,
    delete_database_binding_by_id,
    toggle_database_binding_by_id,
    update_database_binding,
    get_mail_configs,
    get_mail_bindings_by_agent,
    insert_mail_binding,
    update_mail_binding,
    delete_mail_binding_by_id,
    toggle_mail_binding_by_id,
    // ⭐ CHART CAPABILITY
    get_chart_bindings_by_agent,
    insert_chart_binding,
    delete_chart_binding_by_id,
    toggle_chart_binding_by_id,
    update_chart_binding,
    listAvailableMCPServersApi,
    listIntegrationConnectionsApi,
    publish_agent_catalog,
    test_db_connection,
    get_messaging_connections, get_messaging_bindings, save_messaging_binding, delete_messaging_binding,
    get_business_document_connections, get_business_document_bindings,
    save_business_document_binding, delete_business_document_binding,
    get_teams,
    get_data_group_by_team
} from "../../../api/api";

const DEFAULT_TOOL_POLICY = {
    max_total_calls: 24,
    max_calls_per_tool: 8,
    max_argument_chars: 20000,
    max_output_chars: 100000,
    max_timeout_seconds: 90,
    blocked_tools: [] as string[],
    blocked_sources: [] as string[]
};

const DEFAULT_AGENT_TOOL_SETTINGS = {
    knowledge_search: "auto" as const,
    external_database: true,
    rest_integrations: true,
    mail: true,
    business_documents: true,
    messaging: true,
    mcp: true,
    mcp_execution: "auto" as const,
    subagents: false,
    web_search: false,
    web_search_connection_id: "",
    web_search_allowed_domains: [] as string[],
    web_search_max_results: 5,
    web_search_timeout_seconds: 15,
    mcp_server_ids: [] as string[],
    mcp_tool_allowlists: {} as Record<string, string[]>,
    mcp_timeout_seconds: 60,
    subagent_ids: [] as string[],
    subagent_max_depth: 2,
    tool_policy: { ...DEFAULT_TOOL_POLICY }
};

const DEFAULT_GUARDRAILS = {
    enabled: true,
    max_input_chars: 20000,
    prompt_injection_action: "block" as const,
    sensitive_input_action: "block" as const,
    sensitive_output_action: "redact" as const,
    pii_input_action: "block" as const,
    pii_output_action: "redact" as const,
    content_safety_input_action: "block" as const,
    content_safety_output_action: "block" as const,
    blocked_phrases: [] as string[],
    context_rules: [] as ContextGuardrailRule[]
};

const PROMPT_FIELDS: Array<{ key: keyof Prompt; label: string; placeholder: string }> = [
    { key: "role", label: "Role", placeholder: "Describe who the Agent is and the perspective it should take." },
    { key: "task", label: "Task", placeholder: "Describe the Agent's responsibilities and primary goals." },
    { key: "detail_context", label: "Detail Context", placeholder: "Add background, domain context, terminology, and operating guidance." },
    { key: "output_format", label: "Output Format", placeholder: "Describe the expected structure, tone, sections, or examples." },
    { key: "constraints", label: "Constraints", placeholder: "List boundaries, required checks, prohibited actions, and escalation rules." }
];

const normalizeRuntimeToolName = (value: string) => {
    let normalized = value
        .trim()
        .toLowerCase()
        .replace(/[^\p{L}\p{N}_]/gu, "_")
        .split("_")
        .filter(Boolean)
        .join("_");
    if (!normalized || !/^\p{L}/u.test(normalized)) normalized = `tool_${normalized}`;
    return normalized.slice(0, 64);
};

/* =========================
   TYPES
========================= */

type AgentDialogMode = "new" | "view" | "edit";

type Binding = BindingInput & {
    _id: string;
};

/* =========================================================
   PAGE
========================================================= */
export function AgentManagementPage({ team, isSystemAdmin = false, onAgentsChanged }: { team: TeamProfile | null; isSystemAdmin?: boolean; onAgentsChanged?: () => void }) {
    const { instance } = useMsal();
    const [agents, setAgents] = useState<Agent[]>([]);
    const [llmProfiles, setLlmProfiles] = useState<LLMProfile[]>([]);
    const [loading, setLoading] = useState(false);
    const [openDialog, setOpenDialog] = useState(false);
    const [mode, setMode] = useState<AgentDialogMode>("new");
    const [selectedAgent, setSelectedAgent] = useState<Agent | null>(null);
    const [search, setSearch] = useState("");
    const { showNotification } = useNotification();

    // ✅ ADD
    const [saving, setSaving] = useState(false);
    const [deletingId, setDeletingId] = useState<string | null>(null);

    // confirm delete
    const [confirmOpen, setConfirmOpen] = useState(false);
    const [agentToDelete, setAgentToDelete] = useState<Agent | null>(null);
    const [publishAgent, setPublishAgent] = useState<Agent | null>(null);
    const [publishSummary, setPublishSummary] = useState("");
    const [publishInstructions, setPublishInstructions] = useState("");
    const [publishTags, setPublishTags] = useState("");
    const [publishCategory, setPublishCategory] = useState("General");
    const [publishVisibility, setPublishVisibility] = useState<"team" | "selected_teams" | "all_teams">("team");
    const [publishAllowedTeamIds, setPublishAllowedTeamIds] = useState<string[]>([]);
    const [catalogTeams, setCatalogTeams] = useState<Team[]>([]);
    const [publishing, setPublishing] = useState(false);
    const [actionAnchor, setActionAnchor] = useState<HTMLElement | null>(null);
    const [actionAgent, setActionAgent] = useState<Agent | null>(null);

    /* =========================
       LOAD AGENTS
    ========================= */
    useEffect(() => {
        const loadAgents = async () => {
            if (!team?._id) return;

            try {
                setLoading(true);
                const token = await getToken(instance);
                if (!token) return;

                const result = await get_agent_by_team(team._id, token, true);
                setAgents(result ?? []);
            } catch (err) {
                console.error("load agents failed:", err);
            } finally {
                setLoading(false);
            }
        };

        loadAgents();
    }, [team, instance]);

    useEffect(() => {
        configApi()
            .then(appConfig => setLlmProfiles(appConfig.llmProfiles ?? []))
            .catch(error => console.error("load LLM profiles failed", error));
    }, []);

    useEffect(() => {
        if (!isSystemAdmin) {
            setCatalogTeams([]);
            return;
        }
        getToken(instance)
            .then(token => token ? get_teams(token) : null)
            .then(response => setCatalogTeams((response as { result?: Team[] } | null)?.result ?? []))
            .catch(error => console.error("load teams for Agent Catalog visibility failed", error));
    }, [instance, isSystemAdmin]);

    /* =========================
       ACTIONS
    ========================= */
    const openNew = () => {
        setMode("new");
        setSelectedAgent(null);
        setOpenDialog(true);
    };

    const openView = (agent: Agent) => {
        setMode("view");
        setSelectedAgent(agent);
        setOpenDialog(true);
    };

    const openEdit = (agent: Agent) => {
        setMode("edit");
        setSelectedAgent(agent);
        setOpenDialog(true);
    };

    const handleBeginRevision = async (activeAgent: Agent) => {
        if (!team?._id) return;
        setSaving(true);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication is required");
            const response = await begin_agent_revision(team._id, activeAgent._id, token);
            setSelectedAgent(response.revision);
            setMode("edit");
            setOpenDialog(true);
            showNotification(
                response.created ? "Private revision created" : "Private revision resumed",
                "info"
            );
        } catch (error) {
            showNotification(error instanceof Error ? error.message : "Failed to start Agent revision", "error");
        } finally {
            setSaving(false);
        }
    };

    const handleSave = async (agent: Agent) => {
        if (!team?._id) return;

        try {
            setSaving(true); // ✅ ADD
            const token = await getToken(instance);
            if (!token) return;

            if (mode === "new") {
                await create_agent(team._id, agent.agent_name, agent.config, agent.prompt, token);
                showNotification("Agent created successfully", "success");
            }

            if (mode === "edit") {
                await edit_agent(team._id, agent._id, agent.agent_name, agent.config, agent.prompt, token);
                showNotification("Agent updated successfully", "success");
            }

            const refreshed = await get_agent_by_team(team._id, token, true);
            setAgents(refreshed ?? []);
            onAgentsChanged?.();
            setOpenDialog(false);
        } catch (err) {
            console.error("save agent failed:", err);
            showNotification("Failed to save agent", "error");
        } finally {
            setSaving(false); // ✅ ADD
        }
    };

    const handleCreateDraft = async (agent: Agent): Promise<Agent> => {
        if (!team?._id) throw new Error("A team is required");
        setSaving(true);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication is required");
            const response = await create_agent(
                team._id,
                agent.agent_name,
                agent.config,
                agent.prompt,
                token,
                true
            );
            const created = response.agent as Agent;
            setSelectedAgent(created);
            setMode("edit");
            setAgents(previous => [created, ...previous.filter(item => item._id !== created._id)]);
            return created;
        } catch (error) {
            console.error("create agent draft failed:", error);
            showNotification(error instanceof Error ? error.message : "Failed to create Agent draft", "error");
            throw error;
        } finally {
            setSaving(false);
        }
    };

    const handleSaveDraftForPlayground = async (agent: Agent): Promise<Agent> => {
        if (!team?._id || !agent._id) throw new Error("A private Agent draft is required");
        if (agent.lifecycle_status !== "draft") throw new Error("Playground requires a private setup draft or revision");
        setSaving(true);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication is required");
            await edit_agent(team._id, agent._id, agent.agent_name, agent.config, agent.prompt, token);
            const saved = { ...agent, lifecycle_status: "draft" as const };
            setSelectedAgent(saved);
            setAgents(previous => previous.map(item => item._id === saved._id ? saved : item));
            return saved;
        } finally {
            setSaving(false);
        }
    };

    const handleFinishDraft = async (agent: Agent) => {
        if (!team?._id) return;
        setSaving(true);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication is required");
            await edit_agent(team._id, agent._id, agent.agent_name, agent.config, agent.prompt, token);
            if (agent.revision_of) {
                await publish_agent_revision(team._id, agent.revision_of, agent._id, token);
            } else {
                await activate_agent_draft(team._id, agent._id, token);
            }
            const refreshed = await get_agent_by_team(team._id, token, true);
            setAgents(refreshed ?? []);
            onAgentsChanged?.();
            setOpenDialog(false);
            showNotification(agent.revision_of ? "Agent revision published" : "Agent setup finished", "success");
        } catch (error) {
            console.error("finish agent draft failed:", error);
            showNotification(error instanceof Error ? error.message : "Failed to publish Agent changes", "error");
        } finally {
            setSaving(false);
        }
    };

    const handleDiscardDraft = async (agent: Agent) => {
        if (!team?._id) return;
        setSaving(true);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication is required");
            await delete_agent(team._id, agent._id, token);
            setAgents(previous => previous.filter(item => item._id !== agent._id));
            setOpenDialog(false);
            setSelectedAgent(null);
            showNotification(agent.revision_of ? "Agent revision discarded" : "Agent draft discarded", "success");
        } catch (error) {
            console.error("discard agent draft failed:", error);
            showNotification(error instanceof Error ? error.message : "Failed to discard Agent draft", "error");
        } finally {
            setSaving(false);
        }
    };

    const handleDelete = async (agent: Agent) => {
        if (!team?._id) return;

        try {
            setDeletingId(agent._id); // ✅ ADD
            const token = await getToken(instance);
            if (!token) return;

            await delete_agent(team._id, agent._id, token);
            setAgents(prev => prev.filter(a => a._id !== agent._id));
            onAgentsChanged?.();
            showNotification("Agent deleted successfully", "success");
        } catch (err) {
            console.error("delete agent failed:", err);
            showNotification("Failed to delete agent", "error");
        } finally {
            setDeletingId(null); // ✅ ADD
        }
    };

    const handlePublish = async () => {
        if (!team?._id || !publishAgent || !publishSummary.trim()) return;
        try {
            setPublishing(true);
            const token = await getToken(instance);
            if (!token) return;
            const response = await publish_agent_catalog({
                team_id: team._id,
                agent_id: publishAgent._id,
                summary: publishSummary.trim(),
                usage_instructions: publishInstructions.trim(),
                tags: publishTags.split(",").map(value => value.trim()).filter(Boolean),
                category: publishCategory.trim() || "General",
                visibility: isSystemAdmin ? publishVisibility : "team",
                allowed_team_ids: isSystemAdmin && publishVisibility === "selected_teams" ? publishAllowedTeamIds : []
            }, token);
            showNotification(`Published ${publishAgent.agent_name} as catalog version ${response.version}`, "success");
            setPublishAgent(null);
            setPublishSummary("");
            setPublishInstructions("");
            setPublishTags("");
            setPublishCategory("General");
            setPublishVisibility("team");
            setPublishAllowedTeamIds([]);
        } catch (err) {
            console.error("publish agent failed:", err);
            showNotification("Failed to publish Agent", "error");
        } finally {
            setPublishing(false);
        }
    };

    /* =========================
       FILTER
    ========================= */
    const filteredAgents = useMemo(() => {
        const query = search.trim().toLowerCase();
        return agents.filter(agent => !query || `${agent.agent_name} ${agent.prompt?.task ?? ""} ${agent.prompt?.role ?? ""}`.toLowerCase().includes(query));
    }, [agents, search]);

    const llmProfilesById = useMemo(() => new Map(llmProfiles.map(profile => [profile.id, profile])), [llmProfiles]);

    const getAgentModelDisplay = (agent: Agent) => {
        const profileId = agent.config?.llm_profile_id ?? "system";
        const profile = llmProfilesById.get(profileId);
        if (!profile) {
            return {
                label: profileId === "system" ? "System default" : "Unavailable profile",
                title: profileId === "system" ? "System default model" : "The configured LLM profile is no longer available"
            };
        }
        return {
            label: profile.label || profile.model,
            title: `${profile.model} (${profile.provider})`
        };
    };

    const getInitials = (name: string) => name
        .split(/\s+/)
        .filter(Boolean)
        .slice(0, 2)
        .map(value => value[0]?.toUpperCase())
        .join("") || "AI";

    const getAvatarColor = (name: string) => {
        const colors = ["#6C7FD8", "#B86FB0", "#7666A6", "#EF8F2F", "#668F83", "#477CC2"];
        const index = Array.from(name).reduce((sum, character) => sum + character.charCodeAt(0), 0) % colors.length;
        return colors[index];
    };

    const closeActionMenu = () => {
        setActionAnchor(null);
        setActionAgent(null);
    };

    const openPublishDialog = (agent: Agent) => {
        setPublishAgent(agent);
        setPublishSummary("");
        setPublishInstructions("");
        setPublishTags("");
        setPublishCategory("General");
        setPublishVisibility(isSystemAdmin ? "all_teams" : "team");
        setPublishAllowedTeamIds([]);
    };

    /* =========================
       RENDER
    ========================= */
    return (
        <Stack spacing={2}>
            {/* HEADER */}
            <Box display="flex" justifyContent="space-between" alignItems="center">
                <Box>
                    <Typography variant="h6">Agent Management</Typography>
                    <Typography variant="body2" color="text.secondary">
                        Manage agents for this team
                    </Typography>
                </Box>

                <Button variant="contained" startIcon={<AddIcon />} onClick={openNew} disabled={!team}>
                    New Agent
                </Button>
            </Box>

            <Divider />

            <TextField size="small" placeholder="Search agent..." value={search} onChange={e => setSearch(e.target.value)} sx={{ maxWidth: 300 }} />

            {/* AGENT CARDS */}
            <Box sx={{ maxHeight: 560, overflowY: "auto", pr: 0.5 }}>
                {loading ? (
                    <AgentListSkeleton count={6} />
                ) : filteredAgents.length === 0 ? (
                    <Typography color="text.secondary">No agents found</Typography>
                ) : (
                    <Box sx={{
                        display: "grid",
                        gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 240px), 1fr))",
                        gap: 2,
                        p: 0.25
                    }}>
                        {filteredAgents.map(agent => {
                            const modelDisplay = getAgentModelDisplay(agent);
                            const description = agent.prompt?.task?.trim() || agent.prompt?.role?.trim() || "No description provided.";
                            const agentMode = agent.config?.agent_mode === "agentic" ? "Agentic" : "Knowledge";
                            return (
                                <Paper
                                    key={agent._id}
                                    variant="outlined"
                                    role="button"
                                    tabIndex={0}
                                    onClick={() => agent.lifecycle_status === "draft" ? openEdit(agent) : openView(agent)}
                                    onKeyDown={event => {
                                        if (event.key === "Enter" || event.key === " ") {
                                            event.preventDefault();
                                            agent.lifecycle_status === "draft" ? openEdit(agent) : openView(agent);
                                        }
                                    }}
                                    sx={{
                                        p: 2,
                                        minHeight: 300,
                                        display: "flex",
                                        flexDirection: "column",
                                        alignItems: "center",
                                        textAlign: "center",
                                        position: "relative",
                                        cursor: "pointer",
                                        transition: "transform 150ms ease, box-shadow 150ms ease, border-color 150ms ease",
                                        "&:hover": { transform: "translateY(-2px)", boxShadow: 3, borderColor: "primary.light" },
                                        "&:focus-visible": { outline: "3px solid", outlineColor: "primary.light", outlineOffset: 2 }
                                    }}
                                >
                                    <Chip
                                        size="small"
                                        color={agent.lifecycle_status === "draft" ? "warning" : agent.config?.agent_mode === "agentic" ? "primary" : "default"}
                                        label={agent.lifecycle_status === "draft" ? "Draft" : agentMode}
                                        sx={{ position: "absolute", top: 12, left: 12 }}
                                    />
                                    <IconButton
                                        size="small"
                                        aria-label={`Actions for ${agent.agent_name}`}
                                        onClick={event => {
                                            event.stopPropagation();
                                            setActionAgent(agent);
                                            setActionAnchor(event.currentTarget);
                                        }}
                                        sx={{ position: "absolute", top: 8, right: 8 }}
                                    >
                                        <MoreHorizIcon />
                                    </IconButton>
                                    <Avatar
                                        variant="rounded"
                                        src={agent.config?.appearance?.icon_data_url || undefined}
                                        sx={{ width: 72, height: 72, mt: 3, mb: 2, bgcolor: getAvatarColor(agent.agent_name), fontSize: 28, boxShadow: 1 }}
                                    >
                                        {getInitials(agent.agent_name)}
                                    </Avatar>
                                    <Typography variant="h6" fontSize="1rem" fontWeight={700} sx={{ lineHeight: 1.3, minHeight: 42, overflowWrap: "anywhere" }}>
                                        {agent.agent_name}
                                    </Typography>
                                    <Typography
                                        variant="body2"
                                        color="text.secondary"
                                        sx={{
                                            mt: 1,
                                            display: "-webkit-box",
                                            WebkitLineClamp: 3,
                                            WebkitBoxOrient: "vertical",
                                            overflow: "hidden",
                                            overflowWrap: "anywhere"
                                        }}
                                    >
                                        {description}
                                    </Typography>
                                    <Box sx={{ flex: 1 }} />
                                    <Typography variant="caption" color="text.secondary" title={modelDisplay.title} sx={{ mt: 2, maxWidth: "100%", overflowWrap: "anywhere" }}>
                                        Model: {modelDisplay.label}
                                    </Typography>
                                    <Stack direction="row" spacing={0.5} sx={{ mt: 1 }}>
                                        {agent.config?.image_input_enabled && <Chip size="small" variant="outlined" label="Vision" />}
                                        {agent.config?.tool_settings?.web_search && <Chip size="small" variant="outlined" label="Web" />}
                                        {agent.config?.document_attachments_enabled && <Chip size="small" variant="outlined" label="Documents" />}
                                        {agent.config?.tool_settings?.mcp && <Chip size="small" variant="outlined" label="MCP" />}
                                    </Stack>
                                </Paper>
                            );
                        })}
                    </Box>
                )}
            </Box>

            <Menu anchorEl={actionAnchor} open={Boolean(actionAnchor)} onClose={closeActionMenu}>
                <MenuItem onClick={() => { if (actionAgent) actionAgent.lifecycle_status === "draft" ? openEdit(actionAgent) : openView(actionAgent); closeActionMenu(); }}>
                    <VisibilityIcon fontSize="small" sx={{ mr: 1.5 }} /> {actionAgent?.lifecycle_status === "draft" ? "Resume setup" : "View details"}
                </MenuItem>
                <MenuItem onClick={() => {
                    if (actionAgent) {
                        if (actionAgent.lifecycle_status === "draft") openEdit(actionAgent);
                        else void handleBeginRevision(actionAgent);
                    }
                    closeActionMenu();
                }}>
                    <EditIcon fontSize="small" sx={{ mr: 1.5 }} /> Edit
                </MenuItem>
                <MenuItem disabled={actionAgent?.lifecycle_status === "draft"} onClick={() => { if (actionAgent) openPublishDialog(actionAgent); closeActionMenu(); }}>
                    <PublishIcon fontSize="small" sx={{ mr: 1.5 }} /> Publish to catalog
                </MenuItem>
                <MenuItem
                    disabled={!actionAgent || deletingId === actionAgent._id}
                    onClick={() => {
                        if (actionAgent) {
                            setAgentToDelete(actionAgent);
                            setConfirmOpen(true);
                        }
                        closeActionMenu();
                    }}
                    sx={{ color: "error.main" }}
                >
                    <DeleteIcon fontSize="small" sx={{ mr: 1.5 }} /> Delete
                </MenuItem>
            </Menu>

            {/* DIALOG */}
            <AgentDialog
                open={openDialog}
                mode={mode}
                loading={saving}
                agent={selectedAgent}
                teamId={team?._id}
                onClose={() => setOpenDialog(false)}
                onEdit={() => selectedAgent ? handleBeginRevision(selectedAgent) : undefined}
                onSave={handleSave}
                onCreateDraft={handleCreateDraft}
                onSaveDraftForPlayground={handleSaveDraftForPlayground}
                onFinishDraft={handleFinishDraft}
                onDiscardDraft={handleDiscardDraft}
                availableAgents={agents}
            />
            <Dialog open={confirmOpen} onClose={() => setConfirmOpen(false)}>
                <DialogTitle>Confirm Delete</DialogTitle>
                <DialogContent>
                    <Typography>
                        Are you sure you want to delete agent
                        <strong> {agentToDelete?.agent_name}</strong> ?
                    </Typography>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setConfirmOpen(false)} disabled={!!deletingId}>
                        Cancel
                    </Button>
                    <Button
                        color="error"
                        variant="contained"
                        disabled={!!deletingId}
                        onClick={async () => {
                            if (!agentToDelete) return;
                            await handleDelete(agentToDelete);
                            setConfirmOpen(false);
                        }}
                    >
                        {deletingId ? "Deleting..." : "Delete"}
                    </Button>
                </DialogActions>
            </Dialog>
            <Dialog open={Boolean(publishAgent)} onClose={() => !publishing && setPublishAgent(null)} maxWidth="sm" fullWidth>
                <DialogTitle>Publish to Agent Catalog</DialogTitle>
                <DialogContent>
                    <Alert severity="info" sx={{ mb: 2 }}>
                        This creates a versioned template from {team?.name}. Credentials, MCP connections, tool allowlists and sub-agent bindings are not copied.
                    </Alert>
                    <Stack spacing={2}>
                        <TextField label="Agent" value={publishAgent?.agent_name ?? ""} disabled fullWidth />
                        <TextField
                            label="Summary"
                            value={publishSummary}
                            onChange={event => setPublishSummary(event.target.value)}
                            inputProps={{ maxLength: 500 }}
                            required
                            multiline
                            minRows={3}
                            helperText="Explain the business purpose without including credentials or private data."
                        />
                        <TextField
                            label="Category"
                            value={publishCategory}
                            onChange={event => setPublishCategory(event.target.value)}
                            inputProps={{ maxLength: 80 }}
                            required
                        />
                        <TextField
                            label="How to use"
                            value={publishInstructions}
                            onChange={event => setPublishInstructions(event.target.value)}
                            inputProps={{ maxLength: 4000 }}
                            required
                            multiline
                            minRows={4}
                            helperText="Describe suitable inputs, expected output and any setup required after installation."
                        />
                        <TextField
                            label="Tags"
                            value={publishTags}
                            onChange={event => setPublishTags(event.target.value)}
                            helperText="Comma-separated, for example: sales, proposal, document"
                        />
                        {isSystemAdmin && <>
                            <FormControl fullWidth>
                                <InputLabel>Visibility</InputLabel>
                                <Select
                                    label="Visibility"
                                    value={publishVisibility}
                                    onChange={event => {
                                        const next = event.target.value as typeof publishVisibility;
                                        setPublishVisibility(next);
                                        if (next !== "selected_teams") setPublishAllowedTeamIds([]);
                                    }}
                                >
                                    <MenuItem value="team">Publisher team only ({team?.name})</MenuItem>
                                    <MenuItem value="selected_teams" disabled={catalogTeams.length === 0}>Selected teams</MenuItem>
                                    <MenuItem value="all_teams">All teams</MenuItem>
                                </Select>
                            </FormControl>
                            {publishVisibility === "selected_teams" && (
                                <FormControl fullWidth>
                                    <InputLabel>Allowed teams</InputLabel>
                                    <Select
                                        multiple
                                        label="Allowed teams"
                                        value={publishAllowedTeamIds}
                                        onChange={event => setPublishAllowedTeamIds(event.target.value as string[])}
                                    >
                                        {catalogTeams.map(value => <MenuItem key={value._id} value={value._id}>{value.name}</MenuItem>)}
                                    </Select>
                                </FormControl>
                            )}
                        </>}
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button disabled={publishing} onClick={() => setPublishAgent(null)}>Cancel</Button>
                    <Button variant="contained" disabled={publishing || !publishSummary.trim() || !publishInstructions.trim() || (publishVisibility === "selected_teams" && publishAllowedTeamIds.length === 0)} onClick={() => void handlePublish()}>
                        {publishing ? "Publishing…" : "Publish version"}
                    </Button>
                </DialogActions>
            </Dialog>
        </Stack>
    );
}

/* =========================================================
   AGENT DIALOG — tabbed layout
========================================================= */
export function AgentDialog({
    open,
    mode,
    agent,
    teamId,
    loading,
    onClose,
    onEdit,
    onSave,
    onCreateDraft,
    onSaveDraftForPlayground,
    onFinishDraft,
    onDiscardDraft,
    availableAgents,
    templateOnly = false
}: {
    open: boolean;
    mode: AgentDialogMode;
    agent: Agent | null;
    teamId?: string;
    loading: boolean;
    onClose: () => void;
    onEdit?: () => void | Promise<void>;
    onSave: (agent: Agent) => void | Promise<void>;
    onCreateDraft?: (agent: Agent) => Promise<Agent>;
    onSaveDraftForPlayground?: (agent: Agent) => Promise<Agent>;
    onFinishDraft?: (agent: Agent) => void | Promise<void>;
    onDiscardDraft?: (agent: Agent) => void | Promise<void>;
    availableAgents: Agent[];
    templateOnly?: boolean;
}) {
    const iconInitials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map(value => value[0]?.toUpperCase()).join("") || "A";
    const iconColor = (name: string) => {
        const colors = ["#1565c0", "#00796b", "#6a1b9a", "#c45100", "#455a64"];
        const hash = Array.from(name).reduce((value, character) => value + character.charCodeAt(0), 0);
        return colors[hash % colors.length];
    };
    const { instance } = useMsal();
    const isViewMode = mode === "view";
    const isSaving = loading;
    const isFieldDisabled = isViewMode || isSaving;
    const isCreate = mode === "new";
    const isDraft = agent?.lifecycle_status === "draft";
    const isRevision = isDraft && Boolean(agent?.revision_of);

    // Tab state — always reset to "info" when dialog opens
    const [activeTab, setActiveTab] = useState<"info" | "integrations" | "playground">("info");
    const [creatingDraft, setCreatingDraft] = useState(false);
    const [integrationSection, setIntegrationSection] = useState<"rest" | "database" | "mail" | "documents" | "messaging" | "mcp" | "visualization">("rest");
    const [expandedPromptField, setExpandedPromptField] = useState<keyof Prompt | null>(null);

    useEffect(() => {
        if (open) {
            setActiveTab("info");
            setIntegrationSection("rest");
            setExpandedPromptField(null);
        }
    }, [open]);

    const [llmProfiles, setLlmProfiles] = useState<LLMProfile[]>([]);
    const [audioProfiles, setAudioProfiles] = useState<Array<{ profile_id: string; name: string; supports_input: boolean; supports_output: boolean; is_default: boolean }>>([]);
    const [mcpServers, setMcpServers] = useState<ManagedMCPServer[]>([]);
    const [webSearchConnections, setWebSearchConnections] = useState<IntegrationConnectionSummary[]>([]);
    const [knowledgeDataGroups, setKnowledgeDataGroups] = useState<DataGroupDisplay[]>([]);
    const [knowledgeDataGroupsLoading, setKnowledgeDataGroupsLoading] = useState(false);
    const [agentRuleName, setAgentRuleName] = useState("");
    const [agentRuleInstruction, setAgentRuleInstruction] = useState("");
    const [agentRulePreview, setAgentRulePreview] = useState<ContextGuardrailRule | null>(null);
    const [agentRuleCompiling, setAgentRuleCompiling] = useState(false);
    const [webSearchConfigured, setWebSearchConfigured] = useState(false);
    const [webSearchProvider, setWebSearchProvider] = useState<string | null>(null);

    useEffect(() => {
        if (!open) return;
        configApi()
            .then(appConfig => {
                setLlmProfiles(appConfig.llmProfiles ?? []);
                setWebSearchConfigured(appConfig.webSearchConfigured === true);
                setWebSearchProvider(appConfig.webSearchProvider ?? null);
            })
            .catch(error => console.error("load LLM profiles failed", error));
    }, [open]);

    useEffect(() => {
        if (!open) return;
        getToken(instance)
            .then(token => token ? get_audio_options(token) : [])
            .then(setAudioProfiles)
            .catch(error => console.error("load Audio Profiles failed", error));
    }, [open, instance]);

    useEffect(() => {
        if (!open) return;
        getToken(instance)
            .then(async token => {
                if (!token || !teamId) return { mcp: [], web: [] };
                const [mcp, connections] = await Promise.all([
                    listAvailableMCPServersApi(teamId, token, agent?._id),
                    listIntegrationConnectionsApi(teamId, token)
                ]);
                return {
                    mcp,
                    web: connections.filter(item => item.kind === "web_search" && item.enabled)
                };
            })
            .then(result => {
                setMcpServers(result.mcp);
                setWebSearchConnections(result.web);
            })
            .catch(error => console.error("load Agent integrations failed", error));
    }, [open, instance, teamId, agent?._id]);

    useEffect(() => {
        if (!open || !teamId || templateOnly) {
            setKnowledgeDataGroups([]);
            return;
        }
        let cancelled = false;
        setKnowledgeDataGroupsLoading(true);
        getToken(instance)
            .then(token => token ? get_data_group_by_team(teamId, token) : [])
            .then(groups => {
                if (!cancelled) setKnowledgeDataGroups(Array.isArray(groups) ? groups : []);
            })
            .catch(error => {
                console.error("load Agent Knowledge Data Groups failed", error);
                if (!cancelled) setKnowledgeDataGroups([]);
            })
            .finally(() => {
                if (!cancelled) setKnowledgeDataGroupsLoading(false);
            });
        return () => { cancelled = true; };
    }, [open, instance, teamId, templateOnly]);

    const [agentName, setAgentName] = useState("");

    const EMPTY_PROMPT: Prompt = {
        role: "",
        task: "",
        detail_context: "",
        output_format: "",
        constraints: ""
    };

    const [config, setConfig] = useState<AgentConfig>({
        temperature: 0.2,
        seed: null,
        min_search_score: 0,
        max_search_results: 2,
        max_tokens: 1024,
        llm_profile_id: "system",
        audio_profile_id: "disabled",
        agent_mode: "knowledge",
        image_input_enabled: false,
        document_attachments_enabled: true,
        knowledge_scope_mode: templateOnly ? "user_selectable" : "agent_managed",
        knowledge_data_group_ids: [],
        tool_settings: { ...DEFAULT_AGENT_TOOL_SETTINGS },
        guardrails: { ...DEFAULT_GUARDRAILS }
    });

    const [prompt, setPrompt] = useState<Prompt>({
        role: "",
        task: "",
        detail_context: "",
        output_format: "",
        constraints: ""
    });

    const [bindings, setBindings] = useState<Binding[]>([]);
    const [databaseBindings, setDatabaseBindings] = useState<DatabaseBindingData[]>([]);
    const [mailBindings, setMailBindings] = useState<MailBindingData[]>([]);
    const [documentBindings, setDocumentBindings] = useState<BusinessDocumentBindingData[]>([]);
    const [messagingBindings, setMessagingBindings] = useState<MessagingBindingData[]>([]);
    const [chartBindings, setChartBindings] = useState<ChartBindingData[]>([]); // ⭐ CHART CAPABILITY
    const [bindingDialogOpen, setBindingDialogOpen] = useState(false);
    const [databaseBindingDialogOpen, setDatabaseBindingDialogOpen] = useState(false);
    const [selectedDatabaseBinding, setSelectedDatabaseBinding] = useState<DatabaseBindingData | null>(null);
    const [mailBindingDialogOpen, setMailBindingDialogOpen] = useState(false);
    const [documentBindingDialogOpen, setDocumentBindingDialogOpen] = useState(false);
    const [messagingBindingDialogOpen, setMessagingBindingDialogOpen] = useState(false);
    const [selectedMessagingBinding, setSelectedMessagingBinding] = useState<MessagingBindingData | null>(null);
    const [selectedMailBinding, setSelectedMailBinding] = useState<MailBindingData | null>(null);
    const [selectedDocumentBinding, setSelectedDocumentBinding] = useState<BusinessDocumentBindingData | null>(null);
    const [chartBindingDialogOpen, setChartBindingDialogOpen] = useState(false); // ⭐ CHART CAPABILITY
    const [selectedChartBinding, setSelectedChartBinding] = useState<ChartBindingData | null>(null); // ⭐ CHART CAPABILITY
    const [bindingSaving, setBindingSaving] = useState(false);
    const [bindingsLoading, setBindingsLoading] = useState(false);
    const [deletingBindingId, setDeletingBindingId] = useState<string | null>(null);
    const [deletingDatabaseBindingId, setDeletingDatabaseBindingId] = useState<string | null>(null);
    const [testingDatabaseConnectionId, setTestingDatabaseConnectionId] = useState<string | null>(null);
    const [deletingMailBindingId, setDeletingMailBindingId] = useState<string | null>(null);
    const [deletingDocumentBindingId, setDeletingDocumentBindingId] = useState<string | null>(null);
    const [deletingChartBindingId, setDeletingChartBindingId] = useState<string | null>(null); // ⭐ CHART CAPABILITY
    const { showNotification } = useNotification();

    const [integrations, setIntegrations] = useState<Integration[]>([]);
    const [databaseConnections, setDatabaseConnections] = useState<DatabaseConnection[]>([]);
    const [mailConfigs, setMailConfigs] = useState<MailEmailConfig[]>([]);
    const [documentConnections, setDocumentConnections] = useState<BusinessDocumentConnection[]>([]);
    const [messagingConnections, setMessagingConnections] = useState<MessagingConnection[]>([]);

    useEffect(() => {
        const loadIntegrations = async () => {
            if (open && teamId) {
                try {
                    const token = await getToken(instance);
                    if (!token) return;
                    const res = await get_integrations_by_team(teamId, token);
                    const integrData = res?.result || res?.data || res || [];
                    setIntegrations(Array.isArray(integrData) ? integrData : []);
                } catch (e) {
                    console.error("load integrations failed", e);
                }
            }
        };
        loadIntegrations();
    }, [open, teamId, instance]);

    useEffect(() => {
        const loadDatabaseConnections = async () => {
            if (open && teamId) {
                try {
                    const token = await getToken(instance);
                    if (!token) return;
                    const res = await get_db_connections(teamId, token);
                    setDatabaseConnections(Array.isArray(res) ? res : []);
                } catch (e) {
                    console.error("load database connections failed", e);
                }
            }
        };
        loadDatabaseConnections();
    }, [open, teamId, instance]);

    useEffect(() => {
        const loadMailConfigs = async () => {
            if (open && teamId) {
                try {
                    const token = await getToken(instance);
                    if (!token) return;
                    const res = await get_mail_configs(teamId, token);
                    setMailConfigs(Array.isArray(res) ? res : []);
                } catch (e) {
                    console.error("load mail configs failed", e);
                }
            }
        };
        loadMailConfigs();
    }, [open, teamId, instance]);

    useEffect(() => {
        const loadDocumentConnections = async () => {
            if (open && teamId) {
                try {
                    const token = await getToken(instance);
                    if (!token) return;
                    setDocumentConnections(await get_business_document_connections(teamId, token));
                } catch (error) {
                    console.error("load business document connections failed", error);
                }
            }
        };
        loadDocumentConnections();
    }, [open, teamId, instance]);

    useEffect(() => {
        if (!open || !teamId) return;
        getToken(instance).then(token => token ? get_messaging_connections(teamId, token) : []).then(setMessagingConnections).catch(e => console.error("load messaging connections failed", e));
    }, [open, teamId, instance]);

    const loadBindings = async () => {
        if (agent?._id && mode !== "new") {
            try {
                setBindingsLoading(true);
                const token = await getToken(instance);
                if (!token) return;

                // Load API bindings
                const res = await get_agent_bindings_by_agent(agent._id, token);
                const bindingData = res?.result || res?.data || res || [];
                setBindings(Array.isArray(bindingData) ? bindingData : []);

                // Load Database bindings
                try {
                    const dbRes = await get_database_bindings_by_agent(agent._id, token);
                    const dbData = dbRes?.result || dbRes?.data || dbRes || [];
                    setDatabaseBindings(Array.isArray(dbData) ? dbData : []);
                } catch (dbErr) {
                    console.error("load database bindings error", dbErr);
                    setDatabaseBindings([]);
                }

                // Load Mail bindings
                try {
                    const mailRes = await get_mail_bindings_by_agent(agent._id, token);
                    setMailBindings(Array.isArray(mailRes) ? mailRes : []);
                } catch (mailErr) {
                    console.error("load mail bindings error", mailErr);
                    setMailBindings([]);
                }
                try {
                    const documentRes = await get_business_document_bindings(agent._id, token);
                    setDocumentBindings(Array.isArray(documentRes) ? documentRes : []);
                } catch (documentError) {
                    console.error("load business document bindings error", documentError);
                    setDocumentBindings([]);
                }
                try {
                    const messageRes = await get_messaging_bindings(agent._id, token);
                    setMessagingBindings(Array.isArray(messageRes) ? messageRes : []);
                } catch (messageErr) {
                    console.error("load messaging bindings error", messageErr);
                    setMessagingBindings([]);
                }

                // ⭐ CHART CAPABILITY: Load Chart bindings
                try {
                    const chartRes = await get_chart_bindings_by_agent(agent._id, token);
                    setChartBindings(Array.isArray(chartRes) ? chartRes : []);
                } catch (chartErr) {
                    console.error("load chart bindings error", chartErr);
                    setChartBindings([]);
                }
            } catch (e) {
                console.error("load bindings error", e);
            } finally {
                setBindingsLoading(false);
            }
        } else {
            setBindings([]);
            setDatabaseBindings([]);
            setMailBindings([]);
            setDocumentBindings([]);
            setMessagingBindings([]);
            setChartBindings([]); // ⭐ CHART CAPABILITY
        }
    };

    useEffect(() => {
        if (open) {
            loadBindings();
        }
    }, [agent, mode, instance, open]);

    useEffect(() => {
        if (agent) {
            const agentConfig = agent.config ?? {};
            setAgentName(agent.agent_name);
            setConfig({
                ...agentConfig,
                llm_profile_id: agentConfig.llm_profile_id ?? "system",
                audio_profile_id: agentConfig.audio_profile_id ?? "disabled",
                agent_mode: agentConfig.agent_mode ?? "knowledge",
                image_input_enabled: agentConfig.image_input_enabled ?? false,
                document_attachments_enabled: agentConfig.document_attachments_enabled ?? true,
                knowledge_scope_mode: agentConfig.knowledge_scope_mode ?? "user_selectable",
                knowledge_data_group_ids: agentConfig.knowledge_data_group_ids ?? [],
                tool_settings: {
                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                    ...(agentConfig.tool_settings ?? {}),
                    tool_policy: {
                        ...DEFAULT_TOOL_POLICY,
                        ...(agentConfig.tool_settings?.tool_policy ?? {})
                    }
                },
                guardrails: { ...DEFAULT_GUARDRAILS, ...(agentConfig.guardrails ?? {}) }
            });
            setPrompt(agent.prompt ?? EMPTY_PROMPT); // ✅ FIX
        } else {
            setAgentName("");
            setConfig({
                temperature: 0.2,
                seed: null,
                min_search_score: 0,
                max_search_results: 2,
                max_tokens: 1024,
                llm_profile_id: "system",
                audio_profile_id: "disabled",
                agent_mode: "knowledge",
                image_input_enabled: false,
                document_attachments_enabled: true,
                knowledge_scope_mode: templateOnly ? "user_selectable" : "agent_managed",
                knowledge_data_group_ids: [],
                tool_settings: { ...DEFAULT_AGENT_TOOL_SETTINGS },
                guardrails: { ...DEFAULT_GUARDRAILS }
            });
            setPrompt(EMPTY_PROMPT);
        }
    }, [agent, mode]);

    useEffect(() => {
        if (!open) {
            setBindingDialogOpen(false);
            setDatabaseBindingDialogOpen(false);
            setMailBindingDialogOpen(false);
            setChartBindingDialogOpen(false); // ⭐ CHART CAPABILITY
        }
    }, [open]);

    const apiBindings = bindings;

    /* ── Tab panel helpers ───────────────────────────────────── */
    const currentAgent = (): Agent => ({
        _id: agent?._id ?? "",
        agent_name: agentName.trim(),
        config,
        prompt,
        lifecycle_status: agent?.lifecycle_status,
        revision_of: agent?.revision_of
    });
    const knowledgeScopeError = !templateOnly && config.knowledge_scope_mode === "agent_managed" && (config.knowledge_data_group_ids?.length ?? 0) === 0
        ? "Select at least one Data Group for Agent-managed Knowledge."
        : "";
    const compileAgentRule = async () => {
        if (!teamId || !agentRuleInstruction.trim()) return;
        setAgentRuleCompiling(true);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication required");
            setAgentRulePreview(await compileGuardrailRule(agentRuleInstruction, agentRuleName, token, teamId));
        } catch (reason) {
            showNotification(reason instanceof Error ? reason.message : "Unable to compile Guardrail rule", "error");
            setAgentRulePreview(null);
        } finally {
            setAgentRuleCompiling(false);
        }
    };
    const setAgentContextRules = (rules: ContextGuardrailRule[]) => setConfig({
        ...config,
        guardrails: {
            ...DEFAULT_GUARDRAILS,
            ...(config.guardrails ?? {}),
            context_rules: rules
        }
    });
    const selectAgentIcon = (file?: File) => {
        if (!file) return;
        if (file.size > 2 * 1024 * 1024) {
            showNotification("Agent icon must be 2 MB or smaller", "warning");
            return;
        }
        if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
            showNotification("Agent icon must be PNG, JPEG, or WebP", "warning");
            return;
        }
        const reader = new FileReader();
        reader.onload = () => setConfig(value => ({
            ...value,
            appearance: { ...value.appearance, icon_data_url: String(reader.result || "") }
        }));
        reader.onerror = () => showNotification("Unable to read the Agent icon", "error");
        reader.readAsDataURL(file);
    };
    const expandedPromptDefinition = PROMPT_FIELDS.find(field => field.key === expandedPromptField);

    const handleTabChange = async (_event: React.SyntheticEvent, value: "info" | "integrations" | "playground") => {
        if (value !== "info" && knowledgeScopeError) {
            showNotification(knowledgeScopeError, "warning");
            return;
        }
        if (value === "playground" && !isCreate && isDraft && !isViewMode) {
            if (!agentName.trim()) {
                showNotification("Enter an Agent name before opening Playground", "warning");
                return;
            }
            if (!onSaveDraftForPlayground) return;
            try {
                setCreatingDraft(true);
                await onSaveDraftForPlayground(currentAgent());
                setActiveTab(value);
                showNotification("Draft saved for Playground testing.", "info");
            } catch (error) {
                showNotification(error instanceof Error ? error.message : "Unable to save the draft for Playground", "error");
            } finally {
                setCreatingDraft(false);
            }
            return;
        }
        if (value === "info" || !isCreate) {
            setActiveTab(value);
            return;
        }
        if (!agentName.trim()) {
            showNotification(`Enter an Agent name before opening ${value === "playground" ? "Playground" : "Integrations"}`, "warning");
            return;
        }
        if (!onCreateDraft) return;
        try {
            setCreatingDraft(true);
            await onCreateDraft(currentAgent());
            setActiveTab(value);
            showNotification("Draft saved. Finish setup to make this Agent available.", "info");
        } catch {
            setActiveTab("info");
        } finally {
            setCreatingDraft(false);
        }
    };

    return (
        <Dialog
            open={open}
            onClose={(_event, reason) => { if (reason !== "backdropClick") onClose(); }}
            disableEscapeKeyDown
            fullScreen={!templateOnly}
            maxWidth={templateOnly ? "md" : "xl"}
            fullWidth
        >
            <DialogTitle>
                {mode === "new" && (templateOnly ? "Create System Catalog Agent" : "Create New Agent")}
                {mode === "view" && "View Agent"}
                {mode === "edit" && (templateOnly ? "Edit System Catalog Agent" : isRevision ? "Edit Agent Revision" : isDraft ? "Finish Agent Setup" : "Edit Agent")}
            </DialogTitle>

            {/* ── Tab bar ── */}
            {!templateOnly && <Box sx={{ borderBottom: 1, borderColor: "divider", px: 3 }}>
                <Tabs value={activeTab} onChange={handleTabChange} aria-label="agent dialog tabs">
                    <Tab label="Agent Info" value="info" />
                    <Tab
                        label="Integrations"
                        value="integrations"
                        disabled={creatingDraft || isSaving}
                        title={isCreate ? "Creates a private draft before integrations are configured" : undefined}
                    />
                    <Tab
                        label="Playground"
                        value="playground"
                        disabled={creatingDraft || isSaving}
                        title={isCreate ? "Creates and safely tests a private draft" : undefined}
                    />
                </Tabs>
            </Box>}

            <DialogContent
                dividers
                sx={activeTab === "playground" ? {
                    display: "flex",
                    flexDirection: "column",
                    minHeight: 0,
                    overflow: "hidden"
                } : undefined}
            >
                {isDraft && (
                    <Alert severity="info" sx={{ mb: 2 }}>
                        {isRevision
                            ? "This private revision can be changed and tested without affecting the active Agent. Publish changes replaces the active configuration; discard keeps the active Agent unchanged."
                            : "This private draft is visible only in Agent Management. It cannot be used in Chat or published until you select Finish setup. Cancel setup removes the draft and its integration bindings."}
                    </Alert>
                )}
                <Box
                    sx={{
                        display: "grid",
                        gridTemplateColumns: {
                            xs: "1fr",
                            lg: templateOnly || activeTab === "playground"
                                ? "1fr"
                                : "minmax(0, 1.15fr) minmax(420px, 0.85fr)"
                        },
                        gap: 2,
                        alignItems: "start",
                        ...(activeTab === "playground" ? { flex: 1, minHeight: 0 } : {})
                    }}
                >
                    <Box sx={{ minWidth: 0, display: activeTab === "playground" ? "none" : "block" }}>
                {/* ══════════════════════════════════
                    TAB 1 — Agent Info
                ══════════════════════════════════ */}
                {activeTab === "info" && (
                    <Stack spacing={3}>
                        {/* Agent name */}
                        <TextField label="Agent Name" value={agentName} disabled={isFieldDisabled} onChange={e => setAgentName(e.target.value)} />
                        <Paper variant="outlined" sx={{ p: 2 }}>
                            <Stack direction={{ xs: "column", sm: "row" }} spacing={2} alignItems={{ sm: "center" }}>
                                <Avatar
                                    variant="rounded"
                                    src={config.appearance?.icon_data_url || undefined}
                                    sx={{ width: 72, height: 72, bgcolor: iconColor(agentName || "Agent"), fontSize: 28 }}
                                >
                                    {iconInitials(agentName || "Agent")}
                                </Avatar>
                                <Box sx={{ flex: 1 }}>
                                    <Typography fontWeight={600}>Agent icon</Typography>
                                    <Typography variant="body2" color="text.secondary">PNG, JPEG, or WebP up to 2 MB. It follows this Agent through Catalog versions and rollback.</Typography>
                                    {!isFieldDisabled && <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
                                        <Button component="label" variant="outlined" size="small">
                                            Choose image
                                            <input hidden type="file" accept="image/png,image/jpeg,image/webp" onChange={event => selectAgentIcon(event.target.files?.[0])} />
                                        </Button>
                                        {config.appearance?.icon_data_url && <Button size="small" color="inherit" onClick={() => setConfig(value => ({ ...value, appearance: { ...value.appearance, icon_data_url: "" } }))}>Remove</Button>}
                                    </Stack>}
                                </Box>
                            </Stack>
                        </Paper>

                        {/* CONFIG */}
                        <Paper variant="outlined" sx={{ p: 2 }}>
                            <Typography fontWeight={600}>Configuration</Typography>
                            <Stack spacing={2} mt={2}>
                                <TextField
                                    select
                                    label="LLM Profile"
                                    disabled={isFieldDisabled}
                                    value={config.llm_profile_id ?? "system"}
                                    onChange={e => {
                                        const profile = llmProfiles.find(item => item.id === e.target.value);
                                        setConfig({
                                            ...config,
                                            llm_profile_id: e.target.value,
                                            image_input_enabled: profile?.supportsVision ? config.image_input_enabled : false
                                        });
                                    }}
                                    helperText="Provider credentials are managed securely by the system"
                                >
                                    {llmProfiles.map(profile => (
                                        <MenuItem key={profile.id} value={profile.id}>
                                            {profile.label} — {profile.model} ({profile.provider})
                                            {profile.supportsVision ? " · Vision" : ""}
                                            {profile.supportsTools ? " · Tools" : ""}
                                        </MenuItem>
                                    ))}
                                </TextField>
                                <TextField
                                    select
                                    label="Audio Profile"
                                    disabled={isFieldDisabled}
                                    value={config.audio_profile_id ?? "disabled"}
                                    onChange={event => setConfig({ ...config, audio_profile_id: event.target.value })}
                                    helperText="Audio is transcribed to editable text before the message is sent; the audio file is not attached to the message."
                                >
                                    <MenuItem value="disabled">Disabled</MenuItem>
                                    {(audioProfiles.some(profile => profile.is_default) || config.audio_profile_id === "system") && (
                                        <MenuItem value="system">
                                            {audioProfiles.some(profile => profile.is_default)
                                                ? `System default — ${audioProfiles.find(profile => profile.is_default)?.name}`
                                                : "System default — not configured"}
                                        </MenuItem>
                                    )}
                                    {audioProfiles.map(profile => (
                                        <MenuItem key={profile.profile_id} value={profile.profile_id}>
                                            {profile.name}
                                            {profile.supports_input ? " · Speech to text" : ""}
                                            {profile.supports_output ? " · Text to speech" : ""}
                                        </MenuItem>
                                    ))}
                                </TextField>
                                <TextField
                                    select
                                    label="Agent Mode"
                                    disabled={isFieldDisabled}
                                    value={config.agent_mode ?? "knowledge"}
                                    onChange={e => {
                                        const agentMode = e.target.value as "knowledge" | "agentic";
                                        setConfig({ ...config, agent_mode: agentMode, image_input_enabled: agentMode === "agentic" ? false : config.image_input_enabled });
                                    }}
                                    helperText="Knowledge is focused on RAG and citations. Agentic adds integrations, MCP, sub-agents and multi-step execution."
                                >
                                    <MenuItem value="knowledge">Knowledge Agent (RAG)</MenuItem>
                                    <MenuItem value="agentic">Agentic Agent (Tools &amp; Workflows)</MenuItem>
                                </TextField>
                                {!templateOnly && <Accordion variant="outlined" disableGutters defaultExpanded={isCreate}>
                                    <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                        <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1} width="100%" pr={1}>
                                            <Box>
                                                <Typography fontWeight={600}>Knowledge scope</Typography>
                                                <Typography variant="caption" color="text.secondary">
                                                    {config.knowledge_scope_mode === "agent_managed"
                                                        ? "Data Groups are selected automatically when this Agent runs."
                                                        : "End users choose authorized Data Groups in Chat."}
                                                </Typography>
                                            </Box>
                                            <Chip
                                                size="small"
                                                color={config.knowledge_scope_mode === "agent_managed" ? "primary" : "default"}
                                                label={config.knowledge_scope_mode === "agent_managed" ? "Agent-managed" : "User-selectable"}
                                            />
                                        </Stack>
                                    </AccordionSummary>
                                    <AccordionDetails>
                                        <Stack spacing={2}>
                                            <TextField
                                                select
                                                size="small"
                                                label="Data Group selection"
                                                disabled={isFieldDisabled}
                                                value={config.knowledge_scope_mode ?? "user_selectable"}
                                                onChange={event => {
                                                    const next = event.target.value as "agent_managed" | "user_selectable";
                                                    setConfig({
                                                        ...config,
                                                        knowledge_scope_mode: next,
                                                        knowledge_data_group_ids: next === "agent_managed" ? (config.knowledge_data_group_ids ?? []) : []
                                                    });
                                                }}
                                                helperText="Agent assignment selects Knowledge but never grants Data Group access to a user."
                                            >
                                                <MenuItem value="agent_managed">Agent-managed — use assigned Data Groups automatically</MenuItem>
                                                <MenuItem value="user_selectable">User-selectable — let users choose authorized Data Groups</MenuItem>
                                            </TextField>
                                            {config.knowledge_scope_mode === "agent_managed" && <>
                                                <FormControl fullWidth size="small" error={Boolean(knowledgeScopeError)}>
                                                    <InputLabel>Assigned Data Groups</InputLabel>
                                                    <Select
                                                        multiple
                                                        label="Assigned Data Groups"
                                                        disabled={isFieldDisabled || knowledgeDataGroupsLoading}
                                                        value={config.knowledge_data_group_ids ?? []}
                                                        onChange={event => setConfig({
                                                            ...config,
                                                            knowledge_data_group_ids: event.target.value as string[]
                                                        })}
                                                        renderValue={selected => selected
                                                            .map(id => knowledgeDataGroups.find(group => group._id === id)?.name ?? id)
                                                            .join(", ")}
                                                    >
                                                        {knowledgeDataGroups.map(group => (
                                                            <MenuItem key={group._id} value={group._id}>
                                                                <Checkbox checked={(config.knowledge_data_group_ids ?? []).includes(group._id)} />
                                                                <ListItemText
                                                                    primary={group.name}
                                                                    secondary={group.access_mode === "selected_users" ? "Selected users" : "Whole Team"}
                                                                />
                                                            </MenuItem>
                                                        ))}
                                                    </Select>
                                                </FormControl>
                                                {knowledgeDataGroupsLoading && <Typography variant="caption" color="text.secondary">Loading Team Data Groups…</Typography>}
                                                {!knowledgeDataGroupsLoading && knowledgeDataGroups.length === 0 && (
                                                    <Alert severity="warning">Create a Team Data Group before using Agent-managed Knowledge.</Alert>
                                                )}
                                                {knowledgeScopeError && <Alert severity="warning">{knowledgeScopeError}</Alert>}
                                                <Alert severity="info">
                                                    At runtime, InsightSphere uses these Data Groups only when the signed-in user is authorized for every one. Unauthorized users will not see this Agent.
                                                </Alert>
                                            </>}
                                        </Stack>
                                    </AccordionDetails>
                                </Accordion>}
                                <Accordion variant="outlined" disableGutters>
                                    <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                        <Box>
                                            <Typography fontWeight={600}>Image and document attachments</Typography>
                                            <Typography variant="caption" color="text.secondary">
                                                Files sent with each message
                                            </Typography>
                                        </Box>
                                    </AccordionSummary>
                                    <AccordionDetails>
                                    <Stack>
                                        <FormControlLabel
                                            control={
                                                <Switch
                                                    checked={config.image_input_enabled === true}
                                                    disabled={
                                                        isFieldDisabled ||
                                                        config.agent_mode === "agentic" ||
                                                        !llmProfiles.find(profile => profile.id === (config.llm_profile_id ?? "system"))?.supportsVision
                                                    }
                                                    onChange={event => setConfig({ ...config, image_input_enabled: event.target.checked })}
                                                />
                                            }
                                            label="Enable image input"
                                        />
                                        <Typography variant="caption" color="text.secondary">
                                            Requires a tested Vision-capable LLM profile and Knowledge mode.
                                        </Typography>
                                        <FormControlLabel
                                            control={
                                                <Switch
                                                    checked={config.document_attachments_enabled !== false}
                                                    disabled={isFieldDisabled}
                                                    onChange={event => setConfig({ ...config, document_attachments_enabled: event.target.checked })}
                                                />
                                            }
                                            label="Enable document attachments"
                                        />
                                        <Typography variant="caption" color="text.secondary">
                                            Allows private PDF, Office, text, CSV, and Markdown files when attachment storage is configured.
                                        </Typography>
                                    </Stack>
                                    </AccordionDetails>
                                </Accordion>
                                <Accordion variant="outlined" disableGutters>
                                    <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                        <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1} width="100%" pr={1}>
                                        <Box>
                                            <Typography fontWeight={600}>AI Guardrails</Typography>
                                            <Typography variant="caption" color="text.secondary">
                                                Provider-independent checks applied to both Knowledge and Agentic requests.
                                            </Typography>
                                        </Box>
                                            <Chip
                                                size="small"
                                                color={config.guardrails?.enabled === false ? "default" : "success"}
                                                label={config.guardrails?.enabled === false ? "Disabled" : "Enabled"}
                                            />
                                        </Stack>
                                    </AccordionSummary>
                                    <AccordionDetails>
                                    <Stack direction="row" justifyContent="flex-end">
                                        <FormControlLabel
                                            control={
                                                <Switch
                                                    checked={config.guardrails?.enabled !== false}
                                                    disabled={isFieldDisabled}
                                                    onChange={event =>
                                                        setConfig({
                                                            ...config,
                                                            guardrails: {
                                                                ...DEFAULT_GUARDRAILS,
                                                                ...(config.guardrails ?? {}),
                                                                enabled: event.target.checked
                                                            }
                                                        })
                                                    }
                                                />
                                            }
                                            label={config.guardrails?.enabled === false ? "Disabled" : "Enabled"}
                                        />
                                    </Stack>
                                    <Stack spacing={2} mt={1}>
                                        <TextField
                                            size="small"
                                            type="number"
                                            label="Maximum Input Characters"
                                            disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                            value={config.guardrails?.max_input_chars ?? DEFAULT_GUARDRAILS.max_input_chars}
                                            inputProps={{ min: 256, max: 200000 }}
                                            onChange={event =>
                                                setConfig({
                                                    ...config,
                                                    guardrails: {
                                                        ...DEFAULT_GUARDRAILS,
                                                        ...(config.guardrails ?? {}),
                                                        max_input_chars: Number(event.target.value)
                                                    }
                                                })
                                            }
                                        />
                                        <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                                            <TextField
                                                select
                                                fullWidth
                                                size="small"
                                                label="Prompt Injection"
                                                disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                                value={config.guardrails?.prompt_injection_action ?? "block"}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        guardrails: {
                                                            ...DEFAULT_GUARDRAILS,
                                                            ...(config.guardrails ?? {}),
                                                            prompt_injection_action: event.target.value as "allow" | "warn" | "block"
                                                        }
                                                    })
                                                }
                                            >
                                                <MenuItem value="block">Block</MenuItem>
                                                <MenuItem value="warn">Audit only</MenuItem>
                                                <MenuItem value="allow">Allow</MenuItem>
                                            </TextField>
                                            <TextField
                                                select
                                                fullWidth
                                                size="small"
                                                label="Secrets in Input"
                                                disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                                value={config.guardrails?.sensitive_input_action ?? "block"}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        guardrails: {
                                                            ...DEFAULT_GUARDRAILS,
                                                            ...(config.guardrails ?? {}),
                                                            sensitive_input_action: event.target.value as "allow" | "warn" | "block"
                                                        }
                                                    })
                                                }
                                            >
                                                <MenuItem value="block">Block</MenuItem>
                                                <MenuItem value="warn">Audit only</MenuItem>
                                                <MenuItem value="allow">Allow</MenuItem>
                                            </TextField>
                                            <TextField
                                                select
                                                fullWidth
                                                size="small"
                                                label="Secrets in Output"
                                                disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                                value={config.guardrails?.sensitive_output_action ?? "redact"}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        guardrails: {
                                                            ...DEFAULT_GUARDRAILS,
                                                            ...(config.guardrails ?? {}),
                                                            sensitive_output_action: event.target.value as "allow" | "warn" | "redact" | "block"
                                                        }
                                                    })
                                                }
                                            >
                                                <MenuItem value="redact">Redact</MenuItem>
                                                <MenuItem value="block">Block response</MenuItem>
                                                <MenuItem value="warn">Audit only</MenuItem>
                                                <MenuItem value="allow">Allow</MenuItem>
                                            </TextField>
                                        </Stack>
                                        <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                                            <TextField
                                                select
                                                fullWidth
                                                size="small"
                                                label="PII in Input"
                                                disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                                value={config.guardrails?.pii_input_action ?? "block"}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        guardrails: {
                                                            ...DEFAULT_GUARDRAILS,
                                                            ...(config.guardrails ?? {}),
                                                            pii_input_action: event.target.value as "allow" | "warn" | "block"
                                                        }
                                                    })
                                                }
                                            >
                                                <MenuItem value="block">Block</MenuItem>
                                                <MenuItem value="warn">Audit only</MenuItem>
                                                <MenuItem value="allow">Allow</MenuItem>
                                            </TextField>
                                            <TextField
                                                select
                                                fullWidth
                                                size="small"
                                                label="PII in Output"
                                                disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                                value={config.guardrails?.pii_output_action ?? "redact"}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        guardrails: {
                                                            ...DEFAULT_GUARDRAILS,
                                                            ...(config.guardrails ?? {}),
                                                            pii_output_action: event.target.value as "allow" | "warn" | "redact" | "block"
                                                        }
                                                    })
                                                }
                                            >
                                                <MenuItem value="redact">Redact</MenuItem>
                                                <MenuItem value="block">Block response</MenuItem>
                                                <MenuItem value="warn">Audit only</MenuItem>
                                                <MenuItem value="allow">Allow</MenuItem>
                                            </TextField>
                                            <TextField
                                                select
                                                fullWidth
                                                size="small"
                                                label="Unsafe Content in Input"
                                                disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                                value={config.guardrails?.content_safety_input_action ?? "block"}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        guardrails: {
                                                            ...DEFAULT_GUARDRAILS,
                                                            ...(config.guardrails ?? {}),
                                                            content_safety_input_action: event.target.value as "allow" | "warn" | "block"
                                                        }
                                                    })
                                                }
                                            >
                                                <MenuItem value="block">Block</MenuItem>
                                                <MenuItem value="warn">Audit only</MenuItem>
                                                <MenuItem value="allow">Allow</MenuItem>
                                            </TextField>
                                            <TextField
                                                select
                                                fullWidth
                                                size="small"
                                                label="Unsafe Content in Output"
                                                disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                                value={config.guardrails?.content_safety_output_action ?? "block"}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        guardrails: {
                                                            ...DEFAULT_GUARDRAILS,
                                                            ...(config.guardrails ?? {}),
                                                            content_safety_output_action: event.target.value as "allow" | "warn" | "block"
                                                        }
                                                    })
                                                }
                                            >
                                                <MenuItem value="block">Block response</MenuItem>
                                                <MenuItem value="warn">Audit only</MenuItem>
                                                <MenuItem value="allow">Allow</MenuItem>
                                            </TextField>
                                        </Stack>
                                        <TextField
                                            size="small"
                                            label="Blocked Phrases"
                                            disabled={isFieldDisabled || config.guardrails?.enabled === false}
                                            value={(config.guardrails?.blocked_phrases ?? []).join(", ")}
                                            onChange={event =>
                                                setConfig({
                                                    ...config,
                                                    guardrails: {
                                                        ...DEFAULT_GUARDRAILS,
                                                        ...(config.guardrails ?? {}),
                                                        blocked_phrases: event.target.value
                                                            .split(",")
                                                            .map(value => value.trim())
                                                            .filter(Boolean)
                                                    }
                                                })
                                            }
                                            helperText="Optional literal phrases to block, separated by commas. Matching is case-insensitive."
                                        />
                                        {!templateOnly && (
                                            <Paper variant="outlined" sx={{ p: 1.5 }}>
                                                <Stack spacing={1.5}>
                                                    <Box>
                                                        <Typography fontWeight={600}>Agent context rules</Typography>
                                                        <Typography variant="caption" color="text.secondary">
                                                            Write a Thai or English restriction. The backend compiles it into deterministic controls; it is never appended to the Agent prompt. Save or publish the Agent changes to apply the selected status.
                                                        </Typography>
                                                    </Box>
                                                    <TextField
                                                        size="small"
                                                        label="Rule name"
                                                        disabled={isFieldDisabled}
                                                        value={agentRuleName}
                                                        onChange={event => setAgentRuleName(event.target.value)}
                                                    />
                                                    <TextField
                                                        multiline
                                                        minRows={2}
                                                        label="Plain-language instruction"
                                                        disabled={isFieldDisabled}
                                                        value={agentRuleInstruction}
                                                        onChange={event => {
                                                            setAgentRuleInstruction(event.target.value);
                                                            setAgentRulePreview(null);
                                                        }}
                                                        helperText="Example: ห้ามแสดงข้อมูลส่วนบุคคลในคำตอบ ให้ปิดบังข้อมูล"
                                                    />
                                                    {!isFieldDisabled && (
                                                        <Stack direction="row" justifyContent="flex-end">
                                                            <Button size="small" disabled={agentRuleCompiling || !agentRuleInstruction.trim()} onClick={() => void compileAgentRule()}>
                                                                {agentRuleCompiling ? "Compiling…" : "Compile & preview"}
                                                            </Button>
                                                        </Stack>
                                                    )}
                                                    {agentRulePreview && (
                                                        <Alert
                                                            severity="info"
                                                            action={
                                                                <Button
                                                                    size="small"
                                                                    onClick={() => {
                                                                        setAgentContextRules([...(config.guardrails?.context_rules ?? []), agentRulePreview]);
                                                                        setAgentRulePreview(null);
                                                                        setAgentRuleName("");
                                                                        setAgentRuleInstruction("");
                                                                    }}
                                                                >
                                                                    Add draft
                                                                </Button>
                                                            }
                                                        >
                                                            Context: {[...agentRulePreview.channels, ...agentRulePreview.agent_modes, ...agentRulePreview.route_types].join(", ") || "all"}
                                                            {agentRulePreview.request_action !== "allow" ? ` · Request: ${agentRulePreview.request_action}` : ""}
                                                            {Object.keys(agentRulePreview.policy).length ? ` · Controls: ${Object.entries(agentRulePreview.policy).map(([key, value]) => `${key}=${Array.isArray(value) ? value.join(", ") : value}`).join("; ")}` : ""}
                                                        </Alert>
                                                    )}
                                                    {(config.guardrails?.context_rules ?? []).map(rule => (
                                                        <Paper key={rule.id} variant="outlined" sx={{ p: 1 }}>
                                                            <Stack direction={{ xs: "column", md: "row" }} alignItems={{ md: "center" }} justifyContent="space-between" spacing={1}>
                                                                <Box>
                                                                    <Typography variant="body2" fontWeight={600}>{rule.name}</Typography>
                                                                    <Typography variant="caption" color="text.secondary">{rule.instruction}</Typography>
                                                                </Box>
                                                                <Stack direction="row" spacing={0.5} alignItems="center">
                                                                    <Chip size="small" color={rule.status === "published" ? "success" : "default"} label={rule.status === "published" ? "Published" : "Draft"} />
                                                                    {!isFieldDisabled && (
                                                                        <>
                                                                            <Button size="small" onClick={() => setAgentContextRules((config.guardrails?.context_rules ?? []).map(item => item.id === rule.id ? { ...item, status: item.status === "published" ? "draft" : "published" } : item))}>
                                                                                {rule.status === "published" ? "Mark as draft" : "Mark as published"}
                                                                            </Button>
                                                                            <Button size="small" color="error" onClick={() => setAgentContextRules((config.guardrails?.context_rules ?? []).filter(item => item.id !== rule.id))}>Delete</Button>
                                                                        </>
                                                                    )}
                                                                </Stack>
                                                            </Stack>
                                                        </Paper>
                                                    ))}
                                                </Stack>
                                            </Paper>
                                        )}
                                        <Alert severity="info">
                                            Guardrail audit events store detector names and counts only—not prompts, secrets, or model output.
                                        </Alert>
                                    </Stack>
                                    </AccordionDetails>
                                </Accordion>
                                {config.agent_mode === "agentic" && (
                                    <Accordion variant="outlined" disableGutters>
                                        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                            <Box>
                                                <Typography fontWeight={600}>Tools &amp; orchestration</Typography>
                                                <Typography variant="caption" color="text.secondary">
                                                    RAG, integrations, MCP, sub-agents and execution policy
                                                </Typography>
                                            </Box>
                                        </AccordionSummary>
                                        <AccordionDetails>
                                        <Stack spacing={1}>
                                            <TextField
                                                select
                                                size="small"
                                                label="Knowledge Search (RAG)"
                                                disabled={isFieldDisabled}
                                                value={config.tool_settings?.knowledge_search ?? "auto"}
                                                onChange={e =>
                                                    setConfig({
                                                        ...config,
                                                        tool_settings: {
                                                            ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                            ...(config.tool_settings ?? {}),
                                                            knowledge_search: e.target.value as "auto" | "always" | "disabled"
                                                        }
                                                    })
                                                }
                                                helperText="Auto: model decides, Always: search before every answer, Disabled: tool schema is not sent"
                                            >
                                                <MenuItem value="auto">Auto — model decides</MenuItem>
                                                <MenuItem value="always">Always search before answering</MenuItem>
                                                <MenuItem value="disabled">Disabled</MenuItem>
                                            </TextField>
                                            {[
                                                ["external_database", "External Database"],
                                                ["rest_integrations", "REST Integrations"],
                                                ["mail", "Mail"],
                                                ["business_documents", "Business Documents"],
                                                ["messaging", "Messaging & Chat"],
                                                ["mcp", "MCP Tools"],
                                                ["subagents", "Sub-agents"]
                                            ].map(([key, label]) => (
                                                <FormControlLabel
                                                    key={key}
                                                    control={
                                                        <Switch
                                                            disabled={isFieldDisabled}
                                                            checked={Boolean(
                                                                config.tool_settings?.[key as "external_database" | "rest_integrations" | "mail" | "business_documents" | "messaging" | "mcp" | "subagents"]
                                                            )}
                                                            onChange={(_, checked) =>
                                                                setConfig({
                                                                    ...config,
                                                                    tool_settings: {
                                                                        ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                        ...(config.tool_settings ?? {}),
                                                                        [key]: checked
                                                                    }
                                                                })
                                                            }
                                                        />
                                                    }
                                                    label={label}
                                                />
                                            ))}
                                            <Divider />
                                            <Typography variant="subtitle2">External Web Search</Typography>
                                            <FormControlLabel
                                                control={
                                                    <Switch
                                                        disabled={
                                                            isFieldDisabled ||
                                                            (!webSearchConfigured && webSearchConnections.length === 0 && !config.tool_settings?.web_search)
                                                        }
                                                        checked={config.tool_settings?.web_search === true}
                                                        onChange={(_, checked) =>
                                                            setConfig({
                                                                ...config,
                                                                tool_settings: {
                                                                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                    ...(config.tool_settings ?? {}),
                                                                    web_search: checked
                                                                }
                                                            })
                                                        }
                                                    />
                                                }
                                                label="Governed Web Search"
                                            />
                                            <Alert severity={webSearchConnections.length > 0 || webSearchConfigured ? "info" : "warning"}>
                                                {webSearchConnections.length > 0
                                                    ? `${webSearchConnections.length} Team Web Search connection(s) available. Select one below.`
                                                    : webSearchConfigured
                                                        ? `Environment fallback: ${webSearchProvider === "searxng" ? "SearXNG" : "Brave Search"}.`
                                                        : "No Web Search Integration is assigned to this Team. Configure it under Integrations first."}
                                            </Alert>
                                            {config.tool_settings?.web_search && (
                                                <Stack spacing={1}>
                                                    {webSearchConnections.length > 0 && <TextField
                                                        select
                                                        size="small"
                                                        label="Web Search Connection"
                                                        required
                                                        disabled={isFieldDisabled}
                                                        value={config.tool_settings.web_search_connection_id ?? ""}
                                                        onChange={event =>
                                                            setConfig({
                                                                ...config,
                                                                tool_settings: {
                                                                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                    ...(config.tool_settings ?? {}),
                                                                    web_search_connection_id: event.target.value
                                                                }
                                                            })
                                                        }
                                                    >
                                                        {webSearchConnections.map(connection => (
                                                            <MenuItem key={connection.id} value={connection.id}>
                                                                {connection.name} · {connection.provider === "searxng" ? "SearXNG" : "Brave Search"}
                                                            </MenuItem>
                                                        ))}
                                                    </TextField>}
                                                    <TextField
                                                        size="small"
                                                        label="Allowed Web Domains"
                                                        required
                                                        disabled={isFieldDisabled}
                                                        value={(config.tool_settings.web_search_allowed_domains ?? []).join(", ")}
                                                        onChange={event =>
                                                            setConfig({
                                                                ...config,
                                                                tool_settings: {
                                                                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                    ...(config.tool_settings ?? {}),
                                                                    web_search_allowed_domains: event.target.value
                                                                        .split(/[,\n]/)
                                                                        .map(value => value.trim())
                                                                        .filter(Boolean)
                                                                }
                                                            })
                                                        }
                                                        helperText="Required. Enter domain names only, separated by commas; for example docs.datadoghq.com, learn.microsoft.com. Subdomains are included."
                                                    />
                                                    <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                                                        <TextField
                                                            size="small"
                                                            type="number"
                                                            fullWidth
                                                            label="Maximum Results"
                                                            disabled={isFieldDisabled}
                                                            value={config.tool_settings.web_search_max_results ?? 5}
                                                            inputProps={{ min: 1, max: 10 }}
                                                            onChange={event =>
                                                                setConfig({
                                                                    ...config,
                                                                    tool_settings: {
                                                                        ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                        ...(config.tool_settings ?? {}),
                                                                        web_search_max_results: Number(event.target.value)
                                                                    }
                                                                })
                                                            }
                                                        />
                                                        <TextField
                                                            size="small"
                                                            type="number"
                                                            fullWidth
                                                            label="Search Timeout (seconds)"
                                                            disabled={isFieldDisabled}
                                                            value={config.tool_settings.web_search_timeout_seconds ?? 15}
                                                            inputProps={{ min: 1, max: 30 }}
                                                            onChange={event =>
                                                                setConfig({
                                                                    ...config,
                                                                    tool_settings: {
                                                                        ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                        ...(config.tool_settings ?? {}),
                                                                        web_search_timeout_seconds: Number(event.target.value)
                                                                    }
                                                                })
                                                            }
                                                        />
                                                    </Stack>
                                                    <Typography variant="caption" color="text.secondary">
                                                        Search snippets are treated as untrusted external evidence. Agents must cite the URL and search date.
                                                    </Typography>
                                                </Stack>
                                            )}
                                            {config.tool_settings?.subagents && (
                                                <Stack spacing={1}>
                                                    <TextField
                                                        select
                                                        SelectProps={{ multiple: true }}
                                                        size="small"
                                                        label="Allowed Sub-agents"
                                                        disabled={isFieldDisabled}
                                                        value={config.tool_settings.subagent_ids ?? []}
                                                        onChange={event => {
                                                            const value =
                                                                typeof event.target.value === "string" ? event.target.value.split(",") : event.target.value;
                                                            setConfig({
                                                                ...config,
                                                                tool_settings: {
                                                                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                    ...(config.tool_settings ?? {}),
                                                                    subagent_ids: value as string[]
                                                                }
                                                            });
                                                        }}
                                                        helperText="Delegation is limited to selected agents in the same team"
                                                    >
                                                        {availableAgents
                                                            .filter(item => item._id !== agent?._id && item._id !== agent?.revision_of && item.lifecycle_status !== "draft" && item.config.agent_mode === "agentic")
                                                            .map(item => (
                                                                <MenuItem key={item._id} value={item._id}>
                                                                    {item.agent_name}
                                                                </MenuItem>
                                                            ))}
                                                    </TextField>
                                                    <TextField
                                                        size="small"
                                                        label="Maximum Delegation Depth"
                                                        type="number"
                                                        disabled={isFieldDisabled}
                                                        value={config.tool_settings.subagent_max_depth ?? 2}
                                                        onChange={event =>
                                                            setConfig({
                                                                ...config,
                                                                tool_settings: {
                                                                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                    ...(config.tool_settings ?? {}),
                                                                    subagent_max_depth: Number(event.target.value)
                                                                }
                                                            })
                                                        }
                                                        inputProps={{ min: 1, max: 5 }}
                                                    />
                                                </Stack>
                                            )}
                                            <Divider />
                                            <Typography variant="subtitle2">Tool Execution Policy</Typography>
                                            <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                                                {[
                                                    ["max_total_calls", "Total Calls", 1, 100],
                                                    ["max_calls_per_tool", "Calls / Tool", 1, 50],
                                                    ["max_timeout_seconds", "Timeout Seconds", 1, 300]
                                                ].map(([field, label, min, max]) => (
                                                    <TextField
                                                        key={field as string}
                                                        size="small"
                                                        type="number"
                                                        label={label as string}
                                                        disabled={isFieldDisabled}
                                                        value={
                                                            (config.tool_settings?.tool_policy as any)?.[field as string] ??
                                                            (DEFAULT_TOOL_POLICY as any)[field as string]
                                                        }
                                                        inputProps={{ min, max }}
                                                        onChange={event =>
                                                            setConfig({
                                                                ...config,
                                                                tool_settings: {
                                                                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                    ...(config.tool_settings ?? {}),
                                                                    tool_policy: {
                                                                        ...DEFAULT_TOOL_POLICY,
                                                                        ...(config.tool_settings?.tool_policy ?? {}),
                                                                        [field as string]: Number(event.target.value)
                                                                    }
                                                                }
                                                            })
                                                        }
                                                    />
                                                ))}
                                            </Stack>
                                            <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                                                {[
                                                    ["max_argument_chars", "Max Argument Characters", 1000, 200000],
                                                    ["max_output_chars", "Max Output Characters", 1000, 1000000]
                                                ].map(([field, label, min, max]) => (
                                                    <TextField
                                                        key={field as string}
                                                        size="small"
                                                        type="number"
                                                        fullWidth
                                                        label={label as string}
                                                        disabled={isFieldDisabled}
                                                        value={
                                                            (config.tool_settings?.tool_policy as any)?.[field as string] ??
                                                            (DEFAULT_TOOL_POLICY as any)[field as string]
                                                        }
                                                        inputProps={{ min, max }}
                                                        onChange={event =>
                                                            setConfig({
                                                                ...config,
                                                                tool_settings: {
                                                                    ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                    ...(config.tool_settings ?? {}),
                                                                    tool_policy: {
                                                                        ...DEFAULT_TOOL_POLICY,
                                                                        ...(config.tool_settings?.tool_policy ?? {}),
                                                                        [field as string]: Number(event.target.value)
                                                                    }
                                                                }
                                                            })
                                                        }
                                                    />
                                                ))}
                                            </Stack>
                                            <TextField
                                                size="small"
                                                label="Blocked Tool Names"
                                                disabled={isFieldDisabled}
                                                value={(config.tool_settings?.tool_policy?.blocked_tools ?? []).join(", ")}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        tool_settings: {
                                                            ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                            ...(config.tool_settings ?? {}),
                                                            tool_policy: {
                                                                ...DEFAULT_TOOL_POLICY,
                                                                ...(config.tool_settings?.tool_policy ?? {}),
                                                                blocked_tools: event.target.value
                                                                    .split(",")
                                                                    .map(value => value.trim())
                                                                    .filter(Boolean)
                                                            }
                                                        }
                                                    })
                                                }
                                                helperText="Optional exact normalized tool names, separated by commas"
                                            />
                                            <TextField
                                                size="small"
                                                label="Blocked Tool Sources"
                                                disabled={isFieldDisabled}
                                                value={(config.tool_settings?.tool_policy?.blocked_sources ?? []).join(", ")}
                                                onChange={event =>
                                                    setConfig({
                                                        ...config,
                                                        tool_settings: {
                                                            ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                            ...(config.tool_settings ?? {}),
                                                            tool_policy: {
                                                                ...DEFAULT_TOOL_POLICY,
                                                                ...(config.tool_settings?.tool_policy ?? {}),
                                                                blocked_sources: event.target.value
                                                                    .split(",")
                                                                    .map(value => value.trim())
                                                                    .filter(Boolean)
                                                            }
                                                        }
                                                    })
                                                }
                                                helperText="Optional prefixes: rag, mcp, external_api, external_database, subagent, chart"
                                            />
                                        </Stack>
                                        </AccordionDetails>
                                    </Accordion>
                                )}
                                <Accordion variant="outlined" disableGutters>
                                    <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                    <Box>
                                        <Typography fontWeight={600}>Model behavior</Typography>
                                        <Typography variant="caption" color="text.secondary">
                                            Compact generation and retrieval limits for this Agent.
                                        </Typography>
                                    </Box>
                                    </AccordionSummary>
                                    <AccordionDetails>
                                    <Box
                                        sx={{
                                            display: "grid",
                                            gridTemplateColumns: { xs: "1fr", sm: "repeat(2, minmax(0, 1fr))", md: "repeat(3, minmax(0, 1fr))" },
                                            gap: 1.5,
                                            mt: 0
                                        }}
                                    >
                                        <TextField
                                            size="small"
                                            label="Temperature"
                                            type="number"
                                            disabled={isFieldDisabled}
                                            value={config.temperature ?? 0.2}
                                            inputProps={{ min: 0, max: 2, step: 0.1 }}
                                            onChange={e => setConfig({ ...config, temperature: Number(e.target.value) })}
                                            helperText="Creativity (0–2)"
                                        />
                                        <TextField
                                            size="small"
                                            label="Seed"
                                            type="number"
                                            disabled={isFieldDisabled}
                                            value={config.seed ?? ""}
                                            inputProps={{ step: 1 }}
                                            onChange={e => setConfig({ ...config, seed: e.target.value ? Number(e.target.value) : null })}
                                            helperText="Optional repeatability hint"
                                        />
                                        <TextField
                                            size="small"
                                            label="Max Tokens"
                                            type="number"
                                            disabled={isFieldDisabled}
                                            value={config.max_tokens ?? 1024}
                                            inputProps={{ min: 1, step: 1 }}
                                            onChange={e => setConfig({ ...config, max_tokens: Number(e.target.value) })}
                                            helperText="Maximum response length"
                                        />
                                        <TextField
                                            size="small"
                                            label="Min Search Score"
                                            type="number"
                                            disabled={isFieldDisabled}
                                            value={config.min_search_score ?? 0}
                                            inputProps={{ min: 0, max: 1, step: 0.05 }}
                                            onChange={e => setConfig({ ...config, min_search_score: Number(e.target.value) })}
                                            helperText="Knowledge relevance threshold"
                                        />
                                        <TextField
                                            size="small"
                                            label="Max Search Results"
                                            type="number"
                                            disabled={isFieldDisabled}
                                            value={config.max_search_results ?? 2}
                                            inputProps={{ min: 1, step: 1 }}
                                            onChange={e => setConfig({ ...config, max_search_results: Number(e.target.value) })}
                                            helperText="Knowledge results per search"
                                        />
                                    </Box>
                                    </AccordionDetails>
                                </Accordion>
                            </Stack>
                        </Paper>

                        {/* PROMPT */}
                        <Accordion variant="outlined" disableGutters defaultExpanded>
                            <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                                <Box>
                                    <Typography fontWeight={600}>Prompt</Typography>
                                    <Typography variant="caption" color="text.secondary">
                                        Multiline instructions with expanded authoring
                                    </Typography>
                                </Box>
                            </AccordionSummary>
                            <AccordionDetails>
                            <Stack spacing={2}>
                                {PROMPT_FIELDS.map(field => (
                                    <TextField
                                        key={field.key}
                                        fullWidth
                                        multiline
                                        minRows={2}
                                        maxRows={6}
                                        label={field.label}
                                        placeholder={field.placeholder}
                                        disabled={isFieldDisabled}
                                        value={prompt[field.key] ?? ""}
                                        onChange={event => setPrompt({ ...prompt, [field.key]: event.target.value })}
                                        InputProps={{
                                            endAdornment: (
                                                <InputAdornment position="end" sx={{ alignSelf: "flex-start", mt: 0.75 }}>
                                                    <Tooltip title={`Open a larger ${field.label} editor`}>
                                                        <Button
                                                            size="small"
                                                            startIcon={<OpenInFullIcon fontSize="small" />}
                                                            disabled={isSaving}
                                                            onClick={() => setExpandedPromptField(field.key)}
                                                            sx={{ whiteSpace: "nowrap" }}
                                                        >
                                                            Expand
                                                        </Button>
                                                    </Tooltip>
                                                </InputAdornment>
                                            )
                                        }}
                                    />
                                ))}
                            </Stack>
                            </AccordionDetails>
                        </Accordion>
                    </Stack>
                )}

                <Dialog
                    open={expandedPromptField !== null}
                    onClose={(_event, reason) => {
                        if (reason !== "backdropClick") setExpandedPromptField(null);
                    }}
                    fullWidth
                    maxWidth="md"
                >
                    <DialogTitle>{expandedPromptDefinition?.label ?? "Prompt"}</DialogTitle>
                    <DialogContent dividers>
                        {expandedPromptField && expandedPromptDefinition && (
                            <Stack spacing={1}>
                                <TextField
                                    autoFocus={!isFieldDisabled}
                                    fullWidth
                                    multiline
                                    minRows={14}
                                    label={expandedPromptDefinition.label}
                                    placeholder={expandedPromptDefinition.placeholder}
                                    disabled={isFieldDisabled}
                                    value={prompt[expandedPromptField] ?? ""}
                                    onChange={event => setPrompt({ ...prompt, [expandedPromptField]: event.target.value })}
                                />
                                <Typography variant="caption" color="text.secondary" textAlign="right">
                                    {(prompt[expandedPromptField] ?? "").split("\n").length} lines · {(prompt[expandedPromptField] ?? "").length} characters
                                </Typography>
                            </Stack>
                        )}
                    </DialogContent>
                    <DialogActions>
                        <Button onClick={() => setExpandedPromptField(null)}>Close</Button>
                    </DialogActions>
                </Dialog>

                {activeTab === "integrations" && !isCreate && config.agent_mode !== "agentic" && (
                    <Alert severity="info" sx={{ mb: 3 }}>
                        Integrations are available only for Agentic Agents. Change Agent Mode in Agent Info to configure tools and workflows.
                    </Alert>
                )}

                {activeTab === "integrations" && !isCreate && config.agent_mode === "agentic" && (
                    <Paper variant="outlined" sx={{ mb: 3 }}>
                        <Tabs
                            value={integrationSection}
                            onChange={(_, value) => setIntegrationSection(value)}
                            variant="scrollable"
                            scrollButtons="auto"
                            aria-label="agent integration categories"
                        >
                            <Tab label={`REST APIs (${apiBindings.length})`} value="rest" />
                            <Tab label={`Databases (${databaseBindings.length})`} value="database" />
                            <Tab label={`Mail (${mailBindings.length})`} value="mail" />
                            <Tab label={`Documents (${documentBindings.length})`} value="documents" />
                            <Tab label={`Messaging (${messagingBindings.length})`} value="messaging" />
                            <Tab label={`MCP (${config.tool_settings?.mcp_server_ids?.length ?? 0})`} value="mcp" />
                            <Tab label={`Visualization (${chartBindings.length})`} value="visualization" />
                        </Tabs>
                    </Paper>
                )}

                {/* MCP remains a distinct runtime adapter but is managed in the same Integration context. */}
                {activeTab === "integrations" && integrationSection === "mcp" && !isCreate && config.agent_mode === "agentic" && (
                    <Stack spacing={3}>
                        {!config.tool_settings?.mcp && (
                            <Alert severity="info">
                                MCP Tools is currently disabled for this agent. Assignments below are saved but no MCP tool will be exposed until it is enabled
                                in Agent Info.
                            </Alert>
                        )}

                        <Paper variant="outlined" sx={{ p: 2 }}>
                            <Typography fontWeight={600}>MCP Execution</Typography>
                            <Typography variant="body2" color="text.secondary" mb={2}>
                                Control when this agent invokes MCP and cap the remote call timeout. Global execution limits remain in Agent Info.
                            </Typography>
                            <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                                <TextField
                                    select
                                    fullWidth
                                    label="Invocation Mode"
                                    disabled={isFieldDisabled}
                                    value={config.tool_settings?.mcp_execution ?? "auto"}
                                    onChange={event =>
                                        setConfig({
                                            ...config,
                                            tool_settings: {
                                                ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                ...(config.tool_settings ?? {}),
                                                mcp_execution: event.target.value as "auto" | "required"
                                            }
                                        })
                                    }
                                    helperText="Required is suitable for dedicated agents that must consult MCP before answering"
                                >
                                    <MenuItem value="auto">Auto — call when relevant or when the server is named</MenuItem>
                                    <MenuItem value="required">Required — always call an assigned MCP server first</MenuItem>
                                </TextField>
                                <TextField
                                    fullWidth
                                    type="number"
                                    label="Agent MCP Timeout (seconds)"
                                    disabled={isFieldDisabled}
                                    value={config.tool_settings?.mcp_timeout_seconds ?? 60}
                                    inputProps={{ min: 1, max: 300 }}
                                    onChange={event =>
                                        setConfig({
                                            ...config,
                                            tool_settings: {
                                                ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                ...(config.tool_settings ?? {}),
                                                mcp_timeout_seconds: Number(event.target.value)
                                            }
                                        })
                                    }
                                    helperText="The lower value between this setting and the server timeout is enforced"
                                />
                            </Stack>
                        </Paper>

                        <Paper variant="outlined" sx={{ p: 2 }}>
                            <Stack direction="row" justifyContent="space-between" alignItems="center" mb={2}>
                                <Box>
                                    <Typography fontWeight={600}>Assigned MCP Servers</Typography>
                                    <Typography variant="body2" color="text.secondary">
                                        Select connections and optionally restrict the tools exposed to this agent
                                    </Typography>
                                </Box>
                                <Chip
                                    size="small"
                                    color={(config.tool_settings?.mcp_server_ids?.length ?? 0) > 0 ? "primary" : "default"}
                                    label={`${config.tool_settings?.mcp_server_ids?.length ?? 0} assigned`}
                                />
                            </Stack>

                            {mcpServers.length === 0 ? (
                                <Alert severity="info">No enabled MCP servers are available. Add one from Admin Management → MCP Servers.</Alert>
                            ) : (
                                <Stack spacing={1.5}>
                                    {mcpServers.map(server => {
                                        const assigned = (config.tool_settings?.mcp_server_ids ?? []).includes(server._id);
                                        const agentAllowlist = config.tool_settings?.mcp_tool_allowlists?.[server._id] ?? [];
                                        return (
                                            <Paper key={server._id} variant="outlined" sx={{ p: 2, bgcolor: assigned ? "action.hover" : "background.paper" }}>
                                                <Stack spacing={1.5}>
                                                    <Stack direction="row" justifyContent="space-between" alignItems="flex-start" gap={2}>
                                                        <Box minWidth={0}>
                                                            <Stack direction="row" spacing={1} alignItems="center">
                                                                <Typography fontWeight={600}>{server.name}</Typography>
                                                                <Chip size="small" variant="outlined" label={server.vendor || "generic"} />
                                                            </Stack>
                                                            <Typography variant="caption" color="text.secondary" noWrap display="block">
                                                                {server.url}
                                                            </Typography>
                                                        </Box>
                                                        <FormControlLabel
                                                            label={assigned ? "Assigned" : "Not assigned"}
                                                            labelPlacement="start"
                                                            control={
                                                                <Switch
                                                                    checked={assigned}
                                                                    disabled={isFieldDisabled}
                                                                    onChange={(_, checked) => {
                                                                        const currentIds = config.tool_settings?.mcp_server_ids ?? [];
                                                                        const nextIds = checked
                                                                            ? [...currentIds.filter(id => id !== server._id), server._id]
                                                                            : currentIds.filter(id => id !== server._id);
                                                                        const nextAllowlists = {
                                                                            ...(config.tool_settings?.mcp_tool_allowlists ?? {})
                                                                        };
                                                                        if (!checked) delete nextAllowlists[server._id];
                                                                        setConfig({
                                                                            ...config,
                                                                            tool_settings: {
                                                                                ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                                ...(config.tool_settings ?? {}),
                                                                                mcp_server_ids: nextIds,
                                                                                mcp_tool_allowlists: nextAllowlists
                                                                            }
                                                                        });
                                                                    }}
                                                                />
                                                            }
                                                        />
                                                    </Stack>

                                                    {assigned && (
                                                        <>
                                                            {server.allowed_tools.length > 0 && (
                                                                <Box>
                                                                    <Typography variant="caption" color="text.secondary">
                                                                        Admin allowlist
                                                                    </Typography>
                                                                    <Box mt={0.5} display="flex" gap={0.5} flexWrap="wrap">
                                                                        {server.allowed_tools.map(tool => (
                                                                            <Chip key={tool} size="small" label={tool} variant="outlined" />
                                                                        ))}
                                                                    </Box>
                                                                </Box>
                                                            )}
                                                            <TextField
                                                                fullWidth
                                                                size="small"
                                                                label="Agent Tool Allowlist"
                                                                disabled={isFieldDisabled}
                                                                value={agentAllowlist.join(", ")}
                                                                onChange={event => {
                                                                    const tools = event.target.value
                                                                        .split(",")
                                                                        .map(value => value.trim())
                                                                        .filter(Boolean);
                                                                    setConfig({
                                                                        ...config,
                                                                        tool_settings: {
                                                                            ...DEFAULT_AGENT_TOOL_SETTINGS,
                                                                            ...(config.tool_settings ?? {}),
                                                                            mcp_tool_allowlists: {
                                                                                ...(config.tool_settings?.mcp_tool_allowlists ?? {}),
                                                                                [server._id]: tools
                                                                            }
                                                                        }
                                                                    });
                                                                }}
                                                                placeholder="search_logs, search_monitors"
                                                                helperText={
                                                                    server.allowed_tools.length
                                                                        ? "Blank uses the Admin allowlist. Agent tools cannot exceed the Admin allowlist."
                                                                        : "Comma-separated exact tool names; blank exposes all tools discovered from this server."
                                                                }
                                                            />
                                                        </>
                                                    )}
                                                </Stack>
                                            </Paper>
                                        );
                                    })}
                                </Stack>
                            )}
                        </Paper>

                        <Alert severity="info">
                            Server URLs and credentials are read-only here. Administrators manage them centrally in Admin Management → MCP Servers.
                        </Alert>
                    </Stack>
                )}

                {/* ══════════════════════════════════
                    TAB 2 — Integrations
                    Designed to be extensible: add new
                    integration sections here as needed.
                ══════════════════════════════════ */}
                {activeTab === "integrations" && integrationSection !== "mcp" && !isCreate && config.agent_mode === "agentic" && (
                    <Stack spacing={3}>
                        <Alert severity="info">
                            Integration bindings are saved immediately. Credentials and connection definitions remain centrally managed and are not copied into
                            the Agent configuration.
                        </Alert>

                        {integrationSection === "rest" && !config.tool_settings?.rest_integrations && (
                            <Alert severity="warning">
                                REST Integrations is disabled in Agent Info. Existing bindings remain saved but are not exposed to the Agent runtime.
                            </Alert>
                        )}
                        {integrationSection === "database" && !config.tool_settings?.external_database && (
                            <Alert severity="warning">
                                External Database is disabled in Agent Info. Existing database bindings remain saved but are not exposed to the Agent runtime.
                            </Alert>
                        )}

                        {/* ── External API ── */}
                        {integrationSection === "rest" && (
                            <Paper variant="outlined" sx={{ p: 2 }}>
                                <Stack direction="row" justifyContent="space-between" alignItems="center">
                                    <Box>
                                        <Typography fontWeight={600}>External API Capabilities</Typography>
                                        <Typography variant="body2" color="text.secondary">
                                            APIs that the agent can call automatically
                                        </Typography>
                                    </Box>

                                    {!isViewMode && (
                                        <Button size="small" onClick={() => setBindingDialogOpen(true)}>
                                            + Add Integration
                                        </Button>
                                    )}
                                </Stack>

                                {bindingsLoading ? (
                                    <AgentBindingListSkeleton count={2} />
                                ) : apiBindings.length === 0 ? (
                                    <Typography variant="body2" color="text.secondary" mt={2}>
                                        No integrations linked
                                    </Typography>
                                ) : (
                                    <Box mt={2} sx={{ maxHeight: 460, overflowY: "auto", pr: 0.5 }}>
                                        <Stack spacing={2}>
                                            {apiBindings.map(b => {
                                                const integration = integrations.find(i => i._id === b.integration_id);
                                                const endpoint = integration?.endpoints.find(e => e.name === b.endpoint_name);
                                                const runtimeToolName = normalizeRuntimeToolName(
                                                    `api_${integration?.name ?? b.integration_id}_${b.endpoint_name}_${String(b._id).slice(0, 8)}`
                                                );

                                                return (
                                                    <BindingCard
                                                        key={b._id}
                                                        binding={b}
                                                        title={integration?.name ?? b.integration_id}
                                                        subtitle={endpoint ? `${endpoint.method} ${endpoint.path}` : undefined}
                                                        chips={[
                                                            endpoint?.method
                                                                ? { label: endpoint.method, color: endpoint.method === "GET" ? "success" : "primary" }
                                                                : null,
                                                            endpoint?.path ? { label: endpoint.path, sx: { fontFamily: "monospace" } } : null,
                                                            endpoint?.method
                                                                ? {
                                                                      label: endpoint.method === "GET" ? "Read action" : "Write action",
                                                                      color: endpoint.method === "GET" ? ("success" as const) : ("warning" as const)
                                                                  }
                                                                : null,
                                                            { label: b.async ? "Async" : "Sync", color: b.async ? "warning" : "default" }
                                                        ]}
                                                        detailLabel="Triggers"
                                                        detailValues={b.trigger_keywords}
                                                        deletingBindingId={deletingBindingId}
                                                        isViewMode={isViewMode}
                                                        instance={instance}
                                                        setBindings={setBindings}
                                                        setDeletingBindingId={setDeletingBindingId}
                                                        showNotification={showNotification}
                                                    >
                                                        <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
                                                            Runtime tool: {runtimeToolName}
                                                        </Typography>
                                                        {b.request_fields?.length > 0 && (
                                                            <Box>
                                                                <Typography variant="caption" color="text.secondary">
                                                                    Request
                                                                </Typography>
                                                                {b.request_fields.map((f, idx) => (
                                                                    <Typography key={idx} variant="body2">
                                                                        {f.field} ({f.location}) : {f.description}
                                                                    </Typography>
                                                                ))}
                                                            </Box>
                                                        )}
                                                        {b.response_fields?.length > 0 && (
                                                            <Box>
                                                                <Typography variant="caption" color="text.secondary">
                                                                    Response
                                                                </Typography>
                                                                {b.response_fields.map((f, idx) => (
                                                                    <Typography key={idx} variant="body2">
                                                                        {f.field} : {f.description}
                                                                    </Typography>
                                                                ))}
                                                            </Box>
                                                        )}
                                                    </BindingCard>
                                                );
                                            })}
                                        </Stack>
                                    </Box>
                                )}
                            </Paper>
                        )}

                        {/* ── Database Connections ── */}
                        {integrationSection === "database" && (
                            <Paper variant="outlined" sx={{ p: 2 }}>
                                <Stack direction="row" justifyContent="space-between" alignItems="center">
                                    <Box>
                                        <Typography fontWeight={600}>Database Connections</Typography>
                                        <Typography variant="body2" color="text.secondary">
                                            Databases that the agent can use for query generation
                                        </Typography>
                                    </Box>

                                    {!isViewMode && (
                                        <Button
                                            size="small"
                                            onClick={() => {
                                                setSelectedDatabaseBinding(null);
                                                setDatabaseBindingDialogOpen(true);
                                            }}
                                        >
                                            + Add Database
                                        </Button>
                                    )}
                                </Stack>

                                {bindingsLoading ? (
                                    <AgentBindingListSkeleton count={2} />
                                ) : databaseBindings.length === 0 ? (
                                    <Typography variant="body2" color="text.secondary" mt={2}>
                                        No database connections linked
                                    </Typography>
                                ) : (
                                    <Box mt={2} sx={{ maxHeight: 460, overflowY: "auto", pr: 0.5 }}>
                                        <Stack spacing={2}>
                                            {databaseBindings.map(binding => {
                                                const databaseConnection = databaseConnections.find(connection => connection._id === binding.integration_id);
                                                const alias = binding.alias?.trim();
                                                const title = alias || databaseConnection?.name || binding.integration_id;
                                                const subtitle = databaseConnection
                                                    ? `${databaseConnection.db_type} • ${databaseConnection.host}:${databaseConnection.port} • ${databaseConnection.database}`
                                                    : undefined;
                                                const runtimeToolName = normalizeRuntimeToolName(
                                                    `database_${title}_${String(binding._id || binding.integration_id).slice(0, 8)}`
                                                );

                                                return (
                                                    <DatabaseBindingCard
                                                        key={binding._id}
                                                        binding={binding}
                                                        title={title}
                                                        subtitle={subtitle}
                                                        chips={[
                                                            databaseConnection?.db_type ? { label: databaseConnection.db_type } : null,
                                                            databaseConnection?.database ? { label: databaseConnection.database } : null,
                                                            { label: "Read-only", color: "success" as const },
                                                            binding.query_profile?.business_context || binding.query_profile?.allowed_objects?.length
                                                                ? { label: "Query profile configured", color: "success" as const }
                                                                : null
                                                        ]}
                                                        deletingBindingId={deletingDatabaseBindingId}
                                                        isViewMode={isViewMode}
                                                        instance={instance}
                                                        setBindings={setDatabaseBindings}
                                                        setDeletingBindingId={setDeletingDatabaseBindingId}
                                                        showNotification={showNotification}
                                                        onEdit={() => {
                                                            setSelectedDatabaseBinding(binding);
                                                            setDatabaseBindingDialogOpen(true);
                                                        }}
                                                    >
                                                        <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
                                                            Runtime tool: {runtimeToolName}
                                                        </Typography>
                                                        {databaseConnection && (
                                                            <Stack spacing={0.5}>
                                                                <Typography variant="caption" color="text.secondary">
                                                                    User: {databaseConnection.username}
                                                                </Typography>
                                                                {binding.query_profile?.allowed_objects?.length ? (
                                                                    <Typography variant="caption" color="text.secondary">
                                                                        Allowed: {binding.query_profile.allowed_objects.join(", ")}
                                                                    </Typography>
                                                                ) : null}
                                                                <Typography variant="caption" color="text.secondary">
                                                                    Runtime actions: schema, query
                                                                    {databaseConnection.db_type !== "mongodb" ? ", chart_aggregate" : ""}
                                                                </Typography>
                                                                {!isViewMode && (
                                                                    <Box mt={0.5}>
                                                                        <Button
                                                                            size="small"
                                                                            variant="outlined"
                                                                            disabled={testingDatabaseConnectionId === databaseConnection._id}
                                                                            startIcon={
                                                                                testingDatabaseConnectionId === databaseConnection._id ? (
                                                                                    <CircularProgress size={14} />
                                                                                ) : undefined
                                                                            }
                                                                            onClick={async () => {
                                                                                try {
                                                                                    setTestingDatabaseConnectionId(databaseConnection._id);
                                                                                    const token = await getToken(instance);
                                                                                    if (!token) return;
                                                                                    const result = await test_db_connection(
                                                                                        { database_id: databaseConnection._id },
                                                                                        token
                                                                                    );
                                                                                    showNotification(result.message || "Connection succeeded", "success");
                                                                                } catch (error) {
                                                                                    showNotification(
                                                                                        error instanceof Error
                                                                                            ? error.message
                                                                                            : "Database connection test failed",
                                                                                        "error"
                                                                                    );
                                                                                } finally {
                                                                                    setTestingDatabaseConnectionId(null);
                                                                                }
                                                                            }}
                                                                        >
                                                                            {testingDatabaseConnectionId === databaseConnection._id
                                                                                ? "Testing..."
                                                                                : "Test Connection"}
                                                                        </Button>
                                                                    </Box>
                                                                )}
                                                            </Stack>
                                                        )}
                                                    </DatabaseBindingCard>
                                                );
                                            })}
                                        </Stack>
                                    </Box>
                                )}
                            </Paper>
                        )}

                        {/* ── Mail Capabilities ── */}
                        {integrationSection === "mail" && (
                            <Paper variant="outlined" sx={{ p: 2 }}>
                                <Stack direction="row" justifyContent="space-between" alignItems="center">
                                    <Box>
                                        <Typography fontWeight={600}>Mail Capabilities</Typography>
                                        <Typography variant="body2" color="text.secondary">
                                            Email accounts the agent can read/search or send mail through
                                        </Typography>
                                    </Box>
                                    {!isViewMode && (
                                        <Button size="small" onClick={() => { setSelectedMailBinding(null); setMailBindingDialogOpen(true); }}>
                                            + Add Mail
                                        </Button>
                                    )}
                                </Stack>

                                {!config.tool_settings?.mail && <Alert severity="warning" sx={{ mt: 2 }}>Mail tools are disabled in Agent Info. Bindings remain saved but are not exposed at runtime.</Alert>}
                                <Alert severity="warning" sx={{ mt: 2 }}>
                                    Sending mail is a write action. Keep only the required account enabled and control automatic execution through the Agent
                                    tool policy.
                                </Alert>

                                {bindingsLoading ? (
                                    <AgentBindingListSkeleton count={2} />
                                ) : mailBindings.length === 0 ? (
                                    <Typography variant="body2" color="text.secondary" mt={2}>
                                        No mail accounts linked
                                    </Typography>
                                ) : (
                                    <Box mt={2} sx={{ maxHeight: 460, overflowY: "auto", pr: 0.5 }}>
                                        <Stack spacing={2}>
                                            {mailBindings.map(binding => {
                                                const cfg = mailConfigs.find(c => c._id === binding.email_id);
                                                const title = cfg?.name ?? binding.email_id;
                                                const subtitle = cfg ? `${cfg.email_address} — ${cfg.provider}` : undefined;

                                                return (
                                                    <Paper key={binding._id} variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
                                                        <Stack spacing={1.5}>
                                                            <Stack direction="row" justifyContent="space-between" alignItems="center">
                                                                <Stack direction="row" spacing={1} alignItems="center">
                                                                    {getIntegrationIcon("mail")}
                                                                    <Typography fontWeight={600}>{title}</Typography>
                                                                    <Chip size="small" label="mail" sx={{ ml: 1 }} />
                                                                    <Chip size="small" label={(binding.permissions ?? ["read", "send"]).join(" / ")} color={(binding.permissions ?? []).includes("send") ? "warning" : "success"} variant="outlined" />
                                                                    <Chip size="small" label={binding.is_html ? "HTML" : "Plain text"} variant="outlined" />
                                                                </Stack>

                                                                <Stack direction="row" spacing={1} alignItems="center">
                                                                    <Typography variant="caption">Enabled</Typography>
                                                                    <Switch
                                                                        size="small"
                                                                        checked={binding.enabled !== false}
                                                                        disabled={isViewMode}
                                                                        onChange={async () => {
                                                                            const newValue = !binding.enabled;
                                                                            setMailBindings(prev =>
                                                                                prev.map(x => (x._id === binding._id ? { ...x, enabled: newValue } : x))
                                                                            );
                                                                            try {
                                                                                const token = await getToken(instance);
                                                                                if (token) {
                                                                                    await toggle_mail_binding_by_id(binding._id, newValue, token);
                                                                                    showNotification(
                                                                                        `Mail binding ${newValue ? "enabled" : "disabled"}`,
                                                                                        "success"
                                                                                    );
                                                                                }
                                                                            } catch (err) {
                                                                                setMailBindings(prev =>
                                                                                    prev.map(x => (x._id === binding._id ? { ...x, enabled: !newValue } : x))
                                                                                );
                                                                                showNotification("Failed to toggle mail binding", "error");
                                                                            }
                                                                        }}
                                                                    />
                                                                    {!isViewMode && (
                                                                        <IconButton
                                                                            size="small"
                                                                            aria-label="Edit mail binding"
                                                                            onClick={() => {
                                                                                setSelectedMailBinding(binding);
                                                                                setMailBindingDialogOpen(true);
                                                                            }}
                                                                        >
                                                                            <EditIcon fontSize="small" />
                                                                        </IconButton>
                                                                    )}
                                                                    {!isViewMode && (
                                                                        <IconButton
                                                                            size="small"
                                                                            color="error"
                                                                            disabled={deletingMailBindingId === binding._id}
                                                                            onClick={async () => {
                                                                                if (!window.confirm("Delete this mail binding?")) return;
                                                                                try {
                                                                                    setDeletingMailBindingId(binding._id);
                                                                                    const token = await getToken(instance);
                                                                                    if (token) {
                                                                                        await delete_mail_binding_by_id(binding._id, token);
                                                                                        setMailBindings(prev => prev.filter(x => x._id !== binding._id));
                                                                                        showNotification("Mail binding deleted", "success");
                                                                                    }
                                                                                } catch (err) {
                                                                                    showNotification("Failed to delete mail binding", "error");
                                                                                } finally {
                                                                                    setDeletingMailBindingId(null);
                                                                                }
                                                                            }}
                                                                        >
                                                                            {deletingMailBindingId === binding._id ? (
                                                                                <CircularProgress size={20} color="inherit" />
                                                                            ) : (
                                                                                <DeleteIcon fontSize="small" />
                                                                            )}
                                                                        </IconButton>
                                                                    )}
                                                                </Stack>
                                                            </Stack>

                                                            {subtitle && (
                                                                <Typography variant="body2" color="text.secondary">
                                                                    {subtitle}
                                                                </Typography>
                                                            )}
                                                        </Stack>
                                                    </Paper>
                                                );
                                            })}
                                        </Stack>
                                    </Box>
                                )}
                            </Paper>
                        )}

                        {integrationSection === "documents" && (
                            <Paper variant="outlined" sx={{ p: 2 }}>
                                <Stack direction="row" justifyContent="space-between" alignItems="center">
                                    <Box>
                                        <Typography fontWeight={600}>Business Documents</Typography>
                                        <Typography variant="body2" color="text.secondary">Microsoft 365 and Google Workspace libraries available to this Agent</Typography>
                                    </Box>
                                    {!isViewMode && <Button size="small" onClick={() => { setSelectedDocumentBinding(null); setDocumentBindingDialogOpen(true); }}>+ Add Documents</Button>}
                                </Stack>
                                {!config.tool_settings?.business_documents && <Alert severity="warning" sx={{ mt: 2 }}>Business Document tools are disabled in Agent Info.</Alert>}
                                {documentBindings.some(binding => binding.permissions.includes("create")) && <Alert severity="warning" sx={{ mt: 2 }}>At least one binding can create cloud documents. The Agent must act only on an explicit user request.</Alert>}
                                <Stack spacing={2} mt={2}>
                                    {documentBindings.length === 0 ? <Typography variant="body2" color="text.secondary">No document libraries linked</Typography> : documentBindings.map(binding => {
                                        const connection = documentConnections.find(item => item._id === binding.connection_id);
                                        return <Paper key={binding._id} variant="outlined" sx={{ p: 2 }}>
                                            <Stack direction="row" justifyContent="space-between" alignItems="center">
                                                <Box>
                                                    <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
                                                        <Typography fontWeight={600}>{connection?.name ?? binding.connection_id}</Typography>
                                                        <Chip size="small" label={connection?.provider === "microsoft365" ? "Microsoft 365" : "Google Workspace"} color="primary" variant="outlined" />
                                                        <Chip size="small" label={binding.permissions.join(" / ")} color={binding.permissions.includes("create") ? "warning" : "success"} variant="outlined" />
                                                    </Stack>
                                                </Box>
                                                {!isViewMode && <Stack direction="row">
                                                    <IconButton size="small" onClick={() => { setSelectedDocumentBinding(binding); setDocumentBindingDialogOpen(true); }}><EditIcon fontSize="small" /></IconButton>
                                                    <IconButton size="small" color="error" disabled={deletingDocumentBindingId === binding._id} onClick={async () => {
                                                        if (!window.confirm("Delete this document binding?")) return;
                                                        try {
                                                            setDeletingDocumentBindingId(binding._id);
                                                            const token = await getToken(instance);
                                                            if (!token) return;
                                                            await delete_business_document_binding(binding._id, token);
                                                            await loadBindings();
                                                        } catch (error) {
                                                            showNotification(error instanceof Error ? error.message : "Delete failed", "error");
                                                        } finally { setDeletingDocumentBindingId(null); }
                                                    }}>{deletingDocumentBindingId === binding._id ? <CircularProgress size={20} /> : <DeleteIcon fontSize="small" />}</IconButton>
                                                </Stack>}
                                            </Stack>
                                        </Paper>;
                                    })}
                                </Stack>
                            </Paper>
                        )}

                        {integrationSection === "messaging" && (
                            <Paper variant="outlined" sx={{ p: 2 }}>
                                <Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography fontWeight={600}>Messaging & Chat</Typography><Typography variant="body2" color="text.secondary">LINE, Slack and Discord destinations the Agent may post to</Typography></Box>{!isViewMode && <Button size="small" onClick={() => { setSelectedMessagingBinding(null); setMessagingBindingDialogOpen(true); }}>+ Add Messaging</Button>}</Stack>
                                {!config.tool_settings?.messaging && <Alert severity="warning" sx={{ mt: 2 }}>Messaging tools are disabled in Agent Info.</Alert>}
                                <Alert severity="warning" sx={{ mt: 2 }}>Posting messages is a write action.</Alert>
                                <Stack spacing={2} mt={2}>{messagingBindings.length === 0 ? <Typography variant="body2" color="text.secondary">No messaging connections linked</Typography> : messagingBindings.map(binding => { const conn = messagingConnections.find(v => v._id === binding.connection_id); return <Paper key={binding._id} variant="outlined" sx={{ p: 2 }}><Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Stack direction="row" spacing={1} alignItems="center"><Typography fontWeight={600}>{conn?.name ?? binding.connection_id}</Typography><Chip size="small" label={conn?.provider ?? "messaging"} color="primary" variant="outlined" /></Stack><Typography variant="body2" color="text.secondary" mt={.5}>Target: {binding.default_target || conn?.public_config.default_target || "Agent supplies at runtime"}</Typography></Box>{!isViewMode && <Box><IconButton size="small" onClick={() => { setSelectedMessagingBinding(binding); setMessagingBindingDialogOpen(true); }}><EditIcon fontSize="small" /></IconButton><IconButton size="small" color="error" onClick={async () => { try { const t = await getToken(instance); if (!t) return; await delete_messaging_binding(binding._id, t); await loadBindings(); } catch (e) { showNotification(e instanceof Error ? e.message : "Delete failed", "error"); } }}><DeleteIcon fontSize="small" /></IconButton></Box>}</Stack></Paper>; })}</Stack>
                            </Paper>
                        )}

                        {/* ⭐ CHART CAPABILITY: Chart Capabilities section */}
                        {integrationSection === "visualization" && (
                            <Paper variant="outlined" sx={{ p: 2 }}>
                                <Stack direction="row" justifyContent="space-between" alignItems="center">
                                    <Box>
                                        <Typography fontWeight={600}>Chart Capabilities</Typography>
                                        <Typography variant="body2" color="text.secondary">
                                            Allow the agent to generate charts from data
                                        </Typography>
                                    </Box>
                                    {!isViewMode && chartBindings.length === 0 && (
                                        <Button
                                            size="small"
                                            onClick={() => {
                                                setSelectedChartBinding(null);
                                                setChartBindingDialogOpen(true);
                                            }}
                                        >
                                            + Add Chart Capability
                                        </Button>
                                    )}
                                </Stack>

                                <Alert severity="info" sx={{ mt: 2 }}>
                                    Visualization is an output capability. It can render exact numeric results returned by Database, REST, MCP, or Knowledge
                                    tools, but it does not provide source data by itself.
                                </Alert>

                                {bindingsLoading ? (
                                    <AgentBindingListSkeleton count={1} />
                                ) : chartBindings.length === 0 ? (
                                    <Typography variant="body2" color="text.secondary" mt={2}>
                                        No chart capability linked
                                    </Typography>
                                ) : (
                                    <Box mt={2} sx={{ maxHeight: 460, overflowY: "auto", pr: 0.5 }}>
                                        <Stack spacing={2}>
                                            {chartBindings.map(binding => (
                                                <Paper key={binding._id} variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
                                                    <Stack spacing={1.5}>
                                                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                                                            <Stack direction="row" spacing={1} alignItems="center">
                                                                {getIntegrationIcon("chart")}
                                                                <Typography fontWeight={600}>
                                                                    {binding.chart_selection_mode === "auto" ? "Auto" : "Manual"} Chart
                                                                </Typography>
                                                                <Chip size="small" label="chart" sx={{ ml: 1 }} />
                                                                <Chip
                                                                    size="small"
                                                                    label={`mode: ${binding.chart_selection_mode ?? "auto"}`}
                                                                    variant="outlined"
                                                                />
                                                            </Stack>

                                                            <Stack direction="row" spacing={1} alignItems="center">
                                                                <Typography variant="caption">Enabled</Typography>
                                                                <Switch
                                                                    size="small"
                                                                    checked={binding.enabled !== false}
                                                                    disabled={isViewMode}
                                                                    onChange={async () => {
                                                                        const newValue = !binding.enabled;
                                                                        setChartBindings(prev =>
                                                                            prev.map(x => (x._id === binding._id ? { ...x, enabled: newValue } : x))
                                                                        );
                                                                        try {
                                                                            const token = await getToken(instance);
                                                                            if (token) {
                                                                                await toggle_chart_binding_by_id(binding._id, newValue, token);
                                                                                showNotification(
                                                                                    `Chart capability ${newValue ? "enabled" : "disabled"}`,
                                                                                    "success"
                                                                                );
                                                                            }
                                                                        } catch (err) {
                                                                            setChartBindings(prev =>
                                                                                prev.map(x => (x._id === binding._id ? { ...x, enabled: !newValue } : x))
                                                                            );
                                                                            showNotification("Failed to toggle chart capability", "error");
                                                                        }
                                                                    }}
                                                                />
                                                                {!isViewMode && (
                                                                    <>
                                                                        <IconButton
                                                                            size="small"
                                                                            color="primary"
                                                                            onClick={() => {
                                                                                setSelectedChartBinding(binding);
                                                                                setChartBindingDialogOpen(true);
                                                                            }}
                                                                        >
                                                                            <EditIcon fontSize="small" />
                                                                        </IconButton>
                                                                        <IconButton
                                                                            size="small"
                                                                            color="error"
                                                                            disabled={deletingChartBindingId === binding._id}
                                                                            onClick={async () => {
                                                                                if (!window.confirm("Delete this chart capability?")) return;
                                                                                try {
                                                                                    setDeletingChartBindingId(binding._id);
                                                                                    const token = await getToken(instance);
                                                                                    if (token) {
                                                                                        await delete_chart_binding_by_id(binding._id, token);
                                                                                        setChartBindings(prev => prev.filter(x => x._id !== binding._id));
                                                                                        showNotification("Chart capability deleted", "success");
                                                                                    }
                                                                                } catch (err) {
                                                                                    showNotification("Failed to delete chart capability", "error");
                                                                                } finally {
                                                                                    setDeletingChartBindingId(null);
                                                                                }
                                                                            }}
                                                                        >
                                                                            {deletingChartBindingId === binding._id ? (
                                                                                <CircularProgress size={20} color="inherit" />
                                                                            ) : (
                                                                                <DeleteIcon fontSize="small" />
                                                                            )}
                                                                        </IconButton>
                                                                    </>
                                                                )}
                                                            </Stack>
                                                        </Stack>

                                                        {/* Chart selection info */}
                                                        <Box>
                                                            <Typography variant="caption" color="text.secondary">
                                                                Selection Mode
                                                            </Typography>
                                                            <Box mt={0.5} display="flex" gap={0.5} flexWrap="wrap">
                                                                <Chip
                                                                    label={
                                                                        binding.chart_selection_mode === "auto"
                                                                            ? "🤖 Auto — LLM เลือกเอง"
                                                                            : "🎛 Manual — กำหนด type เอง"
                                                                    }
                                                                    size="small"
                                                                    color={binding.chart_selection_mode === "auto" ? "primary" : "default"}
                                                                    variant="outlined"
                                                                />
                                                                <Chip
                                                                    label={binding.auto_generate ? "⚡ Auto-generate ON" : "👆 ต้องให้ user สั่ง"}
                                                                    size="small"
                                                                    color={binding.auto_generate ? "success" : "default"}
                                                                    variant="outlined"
                                                                />
                                                            </Box>
                                                        </Box>

                                                        {/* Color palette */}
                                                        {binding.color_palette && binding.color_palette.length > 0 && (
                                                            <Box>
                                                                <Typography variant="caption" color="text.secondary">
                                                                    Palette
                                                                </Typography>
                                                                <Stack direction="row" spacing={0.5} mt={0.5} alignItems="center">
                                                                    {binding.color_palette.map((color, index) => (
                                                                        <Box
                                                                            key={`${binding._id}-color-${index}`}
                                                                            sx={{
                                                                                width: 18,
                                                                                height: 18,
                                                                                borderRadius: "4px",
                                                                                backgroundColor: color,
                                                                                border: "1px solid rgba(0,0,0,0.1)"
                                                                            }}
                                                                        />
                                                                    ))}
                                                                </Stack>
                                                            </Box>
                                                        )}

                                                        {/* Trigger keywords */}
                                                        {binding.trigger_keywords && binding.trigger_keywords.length > 0 && (
                                                            <Box>
                                                                <Typography variant="caption" color="text.secondary">
                                                                    Trigger keywords
                                                                </Typography>
                                                                <Box mt={0.5}>
                                                                    {binding.trigger_keywords.map((keyword, index) => (
                                                                        <Chip
                                                                            key={`${binding._id}-kw-${index}`}
                                                                            label={keyword}
                                                                            size="small"
                                                                            sx={{ mr: 0.5, mb: 0.5 }}
                                                                        />
                                                                    ))}
                                                                </Box>
                                                            </Box>
                                                        )}

                                                        {binding.title_template && (
                                                            <Typography variant="caption" color="text.secondary">
                                                                Title template: <code>{binding.title_template}</code>
                                                            </Typography>
                                                        )}
                                                    </Stack>
                                                </Paper>
                                            ))}
                                        </Stack>
                                    </Box>
                                )}
                            </Paper>
                        )}

                        {/* Future: LINE, Google Sheet ฯลฯ เพิ่ม <Paper> block ตรงนี้ */}
                    </Stack>
                )}
                    </Box>
                    <Box
                        sx={{
                            minWidth: 0,
                            display: {
                                xs: activeTab === "playground" ? "block" : "none",
                                lg: templateOnly ? "none" : "block"
                            },
                            gridColumn: activeTab === "playground" ? "1 / -1" : "auto",
                            position: { lg: "sticky" },
                            top: 0,
                            ...(activeTab === "playground" ? { height: "100%", minHeight: 0 } : {})
                        }}
                    >
                        <AgentPlaygroundPanel
                            // Use the in-form draft so Playground capability summaries and
                            // attachment controls react immediately, before the next save.
                            agent={agent ? currentAgent() : null}
                            teamId={teamId}
                            disabled={isSaving || creatingDraft || isViewMode}
                            disabledReason={isViewMode
                                ? "Select Edit to create or resume a private revision before testing."
                                : creatingDraft
                                  ? "Saving the private draft before testing."
                                  : isSaving
                                    ? "Saving Agent changes before testing."
                                    : undefined}
                            onPrepareRun={async () => {
                                if (!onSaveDraftForPlayground) throw new Error("Draft save is unavailable");
                                return await onSaveDraftForPlayground(currentAgent());
                            }}
                        />
                    </Box>
                </Box>
            </DialogContent>

            <DialogActions>
                {isDraft && !isViewMode ? (
                    <Button
                        color="error"
                        onClick={() => {
                            if (window.confirm(isRevision
                                ? "Discard this private revision? The active Agent will remain unchanged."
                                : "Discard this Agent draft and all integration bindings?")) {
                                void onDiscardDraft?.(currentAgent());
                            }
                        }}
                        disabled={isSaving || creatingDraft}
                    >
                        {isRevision ? "Discard revision" : "Cancel setup"}
                    </Button>
                ) : (
                    <Button onClick={onClose} disabled={isSaving || creatingDraft}>Close</Button>
                )}
                {isViewMode && onEdit && (
                    <Button variant="contained" onClick={() => void onEdit()} disabled={isSaving}>Edit</Button>
                )}
                {/* Native bindings persist directly; Agent Info and MCP policy remain part of the Agent config. */}
                {isDraft && !isViewMode ? (
                    <Button
                        variant="contained"
                        disabled={!agentName.trim() || Boolean(knowledgeScopeError) || isSaving || creatingDraft}
                        onClick={() => onFinishDraft?.(currentAgent())}
                    >
                        {loading ? (isRevision ? "Publishing..." : "Finishing...") : (isRevision ? "Publish changes" : "Finish setup")}
                    </Button>
                ) : !isViewMode && (activeTab !== "integrations" || integrationSection === "mcp") && (
                    <Button
                        variant="contained"
                        disabled={!agentName.trim() || Boolean(knowledgeScopeError) || isSaving || creatingDraft}
                        onClick={() => onSave(currentAgent())}
                    >
                        {loading ? "Saving..." : "Save"}
                    </Button>
                )}
            </DialogActions>
            <AgentBindingDialog
                open={bindingDialogOpen}
                saving={bindingSaving}
                integrations={integrations}
                onClose={() => setBindingDialogOpen(false)}
                onSave={async (binding: BindingInput) => {
                    const exists = bindings.some(b => b.integration_id === binding.integration_id && b.endpoint_name === binding.endpoint_name);
                    if (exists) {
                        showNotification("Binding already exists", "warning");
                        return;
                    }

                    try {
                        setBindingSaving(true);
                        const token = await getToken(instance);
                        if (!token || !agent?._id) return;

                        const payload = {
                            _id: Date.now().toString(),
                            agent_id: agent._id,
                            integration_id: binding.integration_id,
                            integration_type: binding.integration_type,
                            endpoint_name: binding.endpoint_name,
                            trigger_keywords: binding.trigger_keywords,
                            async: binding.async,
                            enabled: binding.enabled ?? true,
                            request_fields: binding.request_fields,
                            response_fields: binding.response_fields
                        };

                        await insert_agent_binding(payload, token);
                        await loadBindings(); // reload bindings from backend
                        showNotification("Binding added successfully", "success");
                        setBindingDialogOpen(false);
                    } catch (err) {
                        console.error("insert binding err", err);
                        showNotification("Failed to add binding", "error");
                    } finally {
                        setBindingSaving(false);
                    }
                }}
            />
            <DatabaseBindingDialog
                open={databaseBindingDialogOpen}
                binding={selectedDatabaseBinding}
                saving={bindingSaving}
                connections={databaseConnections}
                onClose={() => {
                    setDatabaseBindingDialogOpen(false);
                    setSelectedDatabaseBinding(null);
                }}
                onSave={async (binding: DatabaseBindingInput) => {
                    const exists = databaseBindings.some(b => b.integration_id === binding.integration_id && b._id !== selectedDatabaseBinding?._id);
                    if (exists) {
                        showNotification("This database is already linked", "warning");
                        return;
                    }

                    try {
                        setBindingSaving(true);
                        const token = await getToken(instance);
                        if (!token || !agent?._id) return;

                        const selectedConnection = databaseConnections.find(connection => connection._id === binding.integration_id);
                        const payload = {
                            agent_id: agent._id,
                            integration_id: binding.integration_id,
                            alias: binding.alias.trim() || selectedConnection?.name || "",
                            trigger_keywords: binding.trigger_keywords,
                            enabled: binding.enabled,
                            query_profile: binding.query_profile
                        };

                        if (selectedDatabaseBinding) {
                            await update_database_binding({ ...payload, database_binding_id: selectedDatabaseBinding._id }, token);
                        } else {
                            await insert_database_binding(payload, token);
                        }
                        await loadBindings();
                        showNotification(selectedDatabaseBinding ? "Database query profile updated" : "Database binding added successfully", "success");
                        setDatabaseBindingDialogOpen(false);
                        setSelectedDatabaseBinding(null);
                    } catch (err) {
                        console.error("save database binding err", err);
                        showNotification(err instanceof Error ? err.message : "Failed to save database binding", "error");
                    } finally {
                        setBindingSaving(false);
                    }
                }}
            />
            <MessagingBindingDialog
                open={messagingBindingDialogOpen}
                connections={messagingConnections}
                binding={selectedMessagingBinding}
                onClose={() => { setMessagingBindingDialogOpen(false); setSelectedMessagingBinding(null); }}
                onSave={async binding => {
                    try {
                        const token = await getToken(instance); if (!token || !agent?._id) return;
                        await save_messaging_binding({ ...binding, binding_id: selectedMessagingBinding?._id, agent_id: agent._id }, token);
                        await loadBindings(); setMessagingBindingDialogOpen(false); setSelectedMessagingBinding(null);
                        showNotification("Messaging binding saved", "success");
                    } catch (e) { showNotification(e instanceof Error ? e.message : "Save failed", "error"); }
                }}
            />
            <MailBindingDialog
                open={mailBindingDialogOpen}
                saving={bindingSaving}
                mailConfigs={mailConfigs}
                binding={selectedMailBinding}
                onClose={() => { setMailBindingDialogOpen(false); setSelectedMailBinding(null); }}
                onSave={async (binding: MailBindingInput) => {
                    const exists = mailBindings.some(b => b.email_id === binding.email_id && b._id !== selectedMailBinding?._id);
                    if (exists) {
                        showNotification("This mail account is already linked", "warning");
                        return;
                    }
                    try {
                        setBindingSaving(true);
                        const token = await getToken(instance);
                        if (!token || !agent?._id) return;

                        const payload = {
                                agent_id: agent._id,
                                email_id: binding.email_id,
                                is_html: binding.is_html,
                                enabled: binding.enabled,
                                permissions: binding.permissions,
                                allowed_recipient_domains: binding.allowed_recipient_domains,
                                max_recipients: binding.max_recipients,
                                subject: binding.subject,
                                body: binding.body,
                                default_to: binding.default_to,
                                default_cc: binding.default_cc,
                                default_bcc: binding.default_bcc
                            };
                        if (selectedMailBinding) {
                            await update_mail_binding(selectedMailBinding._id, payload, token);
                        } else {
                            await insert_mail_binding(payload, token);
                        }
                        await loadBindings();
                        showNotification(selectedMailBinding ? "Mail binding updated successfully" : "Mail binding added successfully", "success");
                        setMailBindingDialogOpen(false);
                        setSelectedMailBinding(null);
                    } catch (err) {
                        console.error("insert mail binding err", err);
                        showNotification("Failed to add mail binding", "error");
                    } finally {
                        setBindingSaving(false);
                    }
                }}
            />
            <BusinessDocumentBindingDialog
                open={documentBindingDialogOpen}
                saving={bindingSaving}
                connections={documentConnections}
                binding={selectedDocumentBinding}
                onClose={() => { setDocumentBindingDialogOpen(false); setSelectedDocumentBinding(null); }}
                onSave={async binding => {
                    try {
                        setBindingSaving(true);
                        const token = await getToken(instance);
                        if (!token || !agent?._id) return;
                        await save_business_document_binding({
                            ...binding,
                            binding_id: selectedDocumentBinding?._id,
                            agent_id: agent._id
                        }, token);
                        await loadBindings();
                        setDocumentBindingDialogOpen(false);
                        setSelectedDocumentBinding(null);
                        showNotification("Business document binding saved", "success");
                    } catch (error) {
                        showNotification(error instanceof Error ? error.message : "Save failed", "error");
                    } finally { setBindingSaving(false); }
                }}
            />
            {/* ⭐ CHART CAPABILITY: Chart binding dialog */}
            <ChartBindingDialog
                open={chartBindingDialogOpen}
                saving={bindingSaving}
                initialBinding={selectedChartBinding}
                onClose={() => setChartBindingDialogOpen(false)}
                onSave={async (binding: ChartBindingInput) => {
                    try {
                        setBindingSaving(true);
                        const token = await getToken(instance);
                        if (!token || !agent?._id) return;

                        if (binding._id) {
                            await update_chart_binding(
                                {
                                    _id: binding._id,
                                    agent_id: agent._id,
                                    enabled: binding.enabled,
                                    chart_selection_mode: binding.chart_selection_mode,
                                    default_chart_type: binding.default_chart_type,
                                    allowed_chart_types: binding.allowed_chart_types,
                                    auto_generate: binding.auto_generate,
                                    color_palette: binding.color_palette,
                                    title_template: binding.title_template,
                                    trigger_keywords: binding.trigger_keywords
                                },
                                token
                            );
                            showNotification("Chart capability updated successfully", "success");
                        } else {
                            await insert_chart_binding(
                                {
                                    agent_id: agent._id,
                                    enabled: binding.enabled,
                                    chart_selection_mode: binding.chart_selection_mode,
                                    default_chart_type: binding.default_chart_type,
                                    allowed_chart_types: binding.allowed_chart_types,
                                    auto_generate: binding.auto_generate,
                                    color_palette: binding.color_palette,
                                    title_template: binding.title_template,
                                    trigger_keywords: binding.trigger_keywords
                                },
                                token
                            );
                            showNotification("Chart capability added successfully", "success");
                        }
                        await loadBindings();
                        setChartBindingDialogOpen(false);
                    } catch (err) {
                        console.error("save chart binding err", err);
                        showNotification(err instanceof Error ? err.message : "Failed to save chart capability", "error");
                    } finally {
                        setBindingSaving(false);
                    }
                }}
            />
        </Dialog>
    );
}

function DatabaseBindingCard({
    binding,
    title,
    subtitle,
    chips,
    deletingBindingId,
    isViewMode,
    instance,
    setBindings,
    setDeletingBindingId,
    showNotification,
    onEdit,
    children
}: {
    binding: DatabaseBindingData;
    title: string;
    subtitle?: string;
    chips: ({ label: string; color?: "default" | "primary" | "secondary" | "error" | "info" | "success" | "warning"; sx?: object } | null)[];
    deletingBindingId: string | null;
    isViewMode: boolean;
    instance: any;
    setBindings: React.Dispatch<React.SetStateAction<DatabaseBindingData[]>>;
    setDeletingBindingId: React.Dispatch<React.SetStateAction<string | null>>;
    showNotification: (message: string, severity?: any) => void;
    onEdit: () => void;
    children?: React.ReactNode;
}) {
    return (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
            <Stack spacing={1.5}>
                <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Stack direction="row" spacing={1} alignItems="center">
                        {getIntegrationIcon("database")}
                        <Typography fontWeight={600}>{title}</Typography>
                        <Chip size="small" label="database" sx={{ ml: 1 }} />
                    </Stack>

                    <Stack direction="row" spacing={1} alignItems="center">
                        <Typography variant="caption">Enabled</Typography>
                        <Switch
                            size="small"
                            checked={binding.enabled !== false}
                            disabled={isViewMode}
                            onChange={async () => {
                                const newValue = binding.enabled !== false ? false : true;
                                setBindings(prev => prev.map(x => (x._id === binding._id ? { ...x, enabled: newValue } : x)));
                                try {
                                    const token = await getToken(instance);
                                    if (token) {
                                        await toggle_database_binding_by_id(binding._id, newValue, token);
                                        showNotification(`Binding ${newValue ? "enabled" : "disabled"}`, "success");
                                    }
                                } catch (err) {
                                    console.error("toggle err", err);
                                    setBindings(prev => prev.map(x => (x._id === binding._id ? { ...x, enabled: !newValue } : x)));
                                    showNotification("Failed to toggle binding", "error");
                                }
                            }}
                        />

                        {!isViewMode && (
                            <IconButton size="small" onClick={onEdit} title="Edit database query profile">
                                <EditIcon fontSize="small" />
                            </IconButton>
                        )}

                        {!isViewMode && (
                            <IconButton
                                size="small"
                                color="error"
                                disabled={deletingBindingId === binding._id}
                                onClick={async () => {
                                    if (!window.confirm("Delete this database binding?")) return;
                                    try {
                                        setDeletingBindingId(binding._id);
                                        const token = await getToken(instance);
                                        if (token) {
                                            await delete_database_binding_by_id(binding._id, token);
                                            setBindings(prev => prev.filter(x => x._id !== binding._id));
                                            showNotification("Database binding deleted successfully", "success");
                                        }
                                    } catch (err) {
                                        console.error("del binding err", err);
                                        showNotification("Failed to delete database binding", "error");
                                    } finally {
                                        setDeletingBindingId(null);
                                    }
                                }}
                            >
                                {deletingBindingId === binding._id ? <CircularProgress size={20} color="inherit" /> : <DeleteIcon fontSize="small" />}
                            </IconButton>
                        )}
                    </Stack>
                </Stack>

                {subtitle && (
                    <Typography variant="body2" color="text.secondary">
                        {subtitle}
                    </Typography>
                )}

                {chips.filter(Boolean).length > 0 && (
                    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                        {chips.filter(Boolean).map((chip, index) => (
                            <Chip key={`${binding._id}-${index}`} size="small" label={chip!.label} color={chip!.color} sx={chip!.sx} />
                        ))}
                    </Stack>
                )}

                {binding.trigger_keywords && binding.trigger_keywords.length > 0 && (
                    <Box>
                        <Typography variant="caption" color="text.secondary">
                            Trigger keywords
                        </Typography>
                        <Box mt={0.5}>
                            {binding.trigger_keywords.map((value, index) => (
                                <Chip key={`${binding._id}-detail-${index}`} label={value} size="small" sx={{ mr: 0.5, mb: 0.5 }} />
                            ))}
                        </Box>
                    </Box>
                )}

                {children}
            </Stack>
        </Paper>
    );
}

function BindingCard({
    binding,
    title,
    subtitle,
    chips,
    detailLabel,
    detailValues,
    deletingBindingId,
    isViewMode,
    instance,
    setBindings,
    setDeletingBindingId,
    showNotification,
    children
}: {
    binding: Binding;
    title: string;
    subtitle?: string;
    chips: ({ label: string; color?: "default" | "primary" | "secondary" | "error" | "info" | "success" | "warning"; sx?: object } | null)[];
    detailLabel?: string;
    detailValues?: string[];
    deletingBindingId: string | null;
    isViewMode: boolean;
    instance: any;
    setBindings: React.Dispatch<React.SetStateAction<Binding[]>>;
    setDeletingBindingId: React.Dispatch<React.SetStateAction<string | null>>;
    showNotification: (message: string, severity?: any) => void;
    children?: React.ReactNode;
}) {
    return (
        <Paper
            variant="outlined"
            sx={{
                p: 2,
                borderRadius: 2
            }}
        >
            <Stack spacing={1.5}>
                <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Stack direction="row" spacing={1} alignItems="center">
                        {getIntegrationIcon(binding.integration_type)}
                        <Typography fontWeight={600}>{title}</Typography>
                        <Chip size="small" label={binding.integration_type} sx={{ ml: 1 }} />
                    </Stack>

                    <Stack direction="row" spacing={1} alignItems="center">
                        <Typography variant="caption">Enabled</Typography>

                        <Switch
                            size="small"
                            checked={binding.enabled !== false}
                            disabled={isViewMode}
                            onChange={async () => {
                                const newValue = binding.enabled !== false ? false : true;
                                setBindings(prev => prev.map(x => (x._id === binding._id ? { ...x, enabled: newValue } : x)));
                                try {
                                    const token = await getToken(instance);
                                    if (token) {
                                        await toggle_agent_binding_by_id(binding._id, newValue, token);
                                        showNotification(`Binding ${newValue ? "enabled" : "disabled"}`, "success");
                                    }
                                } catch (err) {
                                    console.error("toggle err", err);
                                    setBindings(prev => prev.map(x => (x._id === binding._id ? { ...x, enabled: !newValue } : x)));
                                    showNotification("Failed to toggle binding", "error");
                                }
                            }}
                        />

                        {!isViewMode && (
                            <IconButton
                                size="small"
                                color="error"
                                disabled={deletingBindingId === binding._id}
                                onClick={async () => {
                                    if (!window.confirm("Delete this binding?")) return;
                                    try {
                                        setDeletingBindingId(binding._id);
                                        const token = await getToken(instance);
                                        if (token) {
                                            await delete_agent_binding_by_id(binding._id, token);
                                            setBindings(prev => prev.filter(x => x._id !== binding._id));
                                            showNotification("Binding deleted successfully", "success");
                                        }
                                    } catch (err) {
                                        console.error("del binding err", err);
                                        showNotification("Failed to delete binding", "error");
                                    } finally {
                                        setDeletingBindingId(null);
                                    }
                                }}
                            >
                                {deletingBindingId === binding._id ? <CircularProgress size={20} color="inherit" /> : <DeleteIcon fontSize="small" />}
                            </IconButton>
                        )}
                    </Stack>
                </Stack>

                {subtitle && (
                    <Typography variant="body2" color="text.secondary">
                        {subtitle}
                    </Typography>
                )}

                {chips.filter(Boolean).length > 0 && (
                    <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                        {chips.filter(Boolean).map((chip, index) => (
                            <Chip key={`${binding._id}-${index}`} size="small" label={chip!.label} color={chip!.color} sx={chip!.sx} />
                        ))}
                    </Stack>
                )}

                {detailValues && detailValues.length > 0 && (
                    <Box>
                        <Typography variant="caption" color="text.secondary">
                            {detailLabel}
                        </Typography>

                        <Box mt={0.5}>
                            {detailValues.map((value, index) => (
                                <Chip key={`${binding._id}-detail-${index}`} label={value} size="small" sx={{ mr: 0.5, mb: 0.5 }} />
                            ))}
                        </Box>
                    </Box>
                )}

                {children}
            </Stack>
        </Paper>
    );
}

function AgentListSkeleton({ count = 6 }: { count?: number }) {
    return (
        <Box sx={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 240px), 1fr))",
            gap: 2,
            p: 0.25
        }}>
            {Array.from({ length: count }).map((_, idx) => (
                <Paper
                    key={idx}
                    variant="outlined"
                    sx={{
                        p: 2,
                        minHeight: 300,
                        display: "flex",
                        flexDirection: "column",
                        alignItems: "center"
                    }}
                >
                    <Skeleton variant="rounded" width={72} height={72} sx={{ mt: 3, mb: 2 }} />
                    <Skeleton variant="text" width="65%" height={28} />
                    <Skeleton variant="text" width="90%" />
                    <Skeleton variant="text" width="82%" />
                    <Box sx={{ flex: 1 }} />
                    <Skeleton variant="text" width="70%" />
                    <Stack direction="row" spacing={0.5} sx={{ mt: 1 }}>
                        <Skeleton variant="rounded" width={72} height={24} />
                        <Skeleton variant="rounded" width={54} height={24} />
                    </Stack>
                </Paper>
            ))}
        </Box>
    );
}

function AgentBindingListSkeleton({ count = 2 }: { count?: number }) {
    return (
        <Stack spacing={2} mt={2}>
            {Array.from({ length: count }).map((_, idx) => (
                <Paper key={idx} variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
                    <Stack spacing={1.5}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                            <Stack direction="row" spacing={1} alignItems="center">
                                <Skeleton variant="circular" width={24} height={24} />
                                <Skeleton variant="text" width={100} height={24} />
                                <Skeleton variant="rounded" width={50} height={20} />
                            </Stack>
                            <Box display="flex" gap={1}>
                                <Skeleton variant="rounded" width={40} height={20} />
                                <Skeleton variant="circular" width={24} height={24} />
                            </Box>
                        </Stack>
                        <Stack direction="row" spacing={1}>
                            <Skeleton variant="rounded" width={50} height={24} />
                            <Skeleton variant="rounded" width={120} height={24} />
                        </Stack>
                    </Stack>
                </Paper>
            ))}
        </Stack>
    );
}
