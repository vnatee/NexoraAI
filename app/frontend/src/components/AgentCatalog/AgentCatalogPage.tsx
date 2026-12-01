import { useCallback, useEffect, useMemo, useState } from "react";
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
    FormControl,
    InputLabel,
    InputAdornment,
    IconButton,
    Menu,
    MenuItem,
    Paper,
    Select,
    Stack,
    TextField,
    Typography
} from "@mui/material";
import AddCircleOutlineIcon from "@mui/icons-material/AddCircleOutline";
import MoreHorizIcon from "@mui/icons-material/MoreHoriz";
import SearchIcon from "@mui/icons-material/Search";
import { useMsal } from "@azure/msal-react";

import { Agent, AgentCatalogItem, AgentCatalogUpgradePlan, Team, TeamProfile } from "../../api/models";
import {
    approve_agent_catalog_upgrade,
    archive_agent_catalog,
    create_system_agent_catalog,
    get_agent_catalog_upgrade_plan,
    get_teams,
    install_agent_catalog,
    list_agent_catalog,
    prepare_agent_catalog_upgrade,
    publish_system_agent_catalog_version,
    reject_agent_catalog_upgrade,
    rollback_agent_catalog_upgrade,
    update_agent_catalog
} from "../../api/api";
import { getToken } from "../../authConfig";
import { useNotification } from "../../utill/NotificationProvider";
import { AgentDialog } from "../TeamManagementTabsDialog/Tabs/AgentManagementPage";


type Props = {
    team: TeamProfile | null;
    governance?: boolean;
    canInstall?: boolean;
    onAgentsChanged?: () => void;
};

export function AgentCatalogPage({ team, governance = false, canInstall = false, onAgentsChanged }: Props) {
    const { instance } = useMsal();
    const { showNotification } = useNotification();
    const [items, setItems] = useState<AgentCatalogItem[]>([]);
    const [teams, setTeams] = useState<Team[]>([]);
    const [loading, setLoading] = useState(true);
    const [busyId, setBusyId] = useState<string | null>(null);
    const [search, setSearch] = useState("");
    const [category, setCategory] = useState("All");
    const [error, setError] = useState("");
    const [agentEditorOpen, setAgentEditorOpen] = useState(false);
    const [catalogDraft, setCatalogDraft] = useState<Agent | null>(null);
    const [metadataOpen, setMetadataOpen] = useState(false);
    const [summary, setSummary] = useState("");
    const [instructions, setInstructions] = useState("");
    const [tags, setTags] = useState("");
    const [newCategory, setNewCategory] = useState("General");
    const [visibility, setVisibility] = useState<"selected_teams" | "all_teams">("all_teams");
    const [allowedTeamIds, setAllowedTeamIds] = useState<string[]>([]);
    const [creating, setCreating] = useState(false);
    const [editingItem, setEditingItem] = useState<AgentCatalogItem | null>(null);
    const [archiveItem, setArchiveItem] = useState<AgentCatalogItem | null>(null);
    const [archiveReason, setArchiveReason] = useState("");
    const [archiveConfirmation, setArchiveConfirmation] = useState("");
    const [selectedItem, setSelectedItem] = useState<AgentCatalogItem | null>(null);
    const [menuItem, setMenuItem] = useState<AgentCatalogItem | null>(null);
    const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null);
    const [upgradeItem, setUpgradeItem] = useState<AgentCatalogItem | null>(null);
    const [upgradePlan, setUpgradePlan] = useState<AgentCatalogUpgradePlan | null>(null);
    const [conflictResolution, setConflictResolution] = useState<"preserve_team" | "use_catalog">("preserve_team");
    const [decision, setDecision] = useState<{ kind: "approve" | "reject" | "rollback"; item: AgentCatalogItem } | null>(null);
    const [decisionReason, setDecisionReason] = useState("");
    const [decisionConfirmation, setDecisionConfirmation] = useState("");

    const load = useCallback(async () => {
        try {
            setLoading(true);
            setError("");
            const token = await getToken(instance);
            if (!token) return;
            const [catalog, allTeams] = await Promise.all([
                list_agent_catalog(token, governance ? undefined : team?._id),
                governance ? get_teams(token) : Promise.resolve([])
            ]);
            setItems(catalog);
            setTeams((allTeams as { result?: Team[] })?.result ?? []);
        } catch (caught) {
            console.error("Unable to load Agent Catalog", caught);
            setError("Unable to load Agent Catalog.");
        } finally {
            setLoading(false);
        }
    }, [governance, instance, team?._id]);

    useEffect(() => void load(), [load]);

    const categories = useMemo(
        () => ["All", ...Array.from(new Set(items.map(item => item.category || "General"))).sort()],
        [items]
    );
    const filtered = useMemo(() => {
        const query = search.trim().toLowerCase();
        return items.filter(item =>
            (category === "All" || item.category === category) &&
            (!query || `${item.name} ${item.summary} ${item.publisher_team.name}`.toLowerCase().includes(query))
        );
    }, [category, items, search]);

    const install = async (item: AgentCatalogItem) => {
        if (!team?._id) return;
        try {
            setBusyId(item._id);
            const token = await getToken(instance);
            if (!token) return;
            await install_agent_catalog(item._id, team._id, token);
            showNotification(`${item.name} installed for ${team.name}`, "success");
            onAgentsChanged?.();
            await load();
        } catch (caught) {
            console.error("Unable to install catalog agent", caught);
            showNotification("Unable to install this Agent. Verify its model requirements.", "error");
        } finally {
            setBusyId(null);
        }
    };

    const reviewUpgrade = async (item: AgentCatalogItem) => {
        if (!team?._id) return;
        try {
            setBusyId(item._id);
            const token = await getToken(instance);
            if (!token) return;
            setUpgradePlan(await get_agent_catalog_upgrade_plan(item._id, team._id, token));
            setConflictResolution("preserve_team");
            setUpgradeItem(item);
        } catch (caught) {
            showNotification(caught instanceof Error ? caught.message : "Unable to load the upgrade plan", "error");
        } finally { setBusyId(null); }
    };

    const prepareUpgrade = async () => {
        if (!team?._id || !upgradeItem || !upgradePlan) return;
        try {
            setBusyId(upgradeItem._id);
            const token = await getToken(instance);
            if (!token) return;
            await prepare_agent_catalog_upgrade(upgradeItem._id, {
                team_id: team._id,
                target_version: upgradePlan.target_version,
                conflict_resolution: conflictResolution
            }, token);
            showNotification("Upgrade revision prepared. Review it in Agents or Playground, then approve it here.", "success");
            setUpgradeItem(null); setUpgradePlan(null); setSelectedItem(null);
            await load(); onAgentsChanged?.();
        } catch (caught) {
            showNotification(caught instanceof Error ? caught.message : "Unable to prepare the upgrade", "error");
        } finally { setBusyId(null); }
    };

    const expectedDecisionConfirmation = () => {
        if (!decision) return "";
        if (decision.kind === "reject") return "REJECT UPGRADE";
        const upgrade = decision.kind === "rollback" ? decision.item.rollback_upgrade : decision.item.upgrade_request;
        if (!upgrade) return "";
        return decision.kind === "approve"
            ? `APPROVE UPGRADE v${upgrade.target_version}`
            : `ROLLBACK v${upgrade.target_version} TO v${upgrade.source_version}`;
    };

    const submitDecision = async () => {
        if (!decision || !team?._id) return;
        const upgrade = decision.kind === "rollback" ? decision.item.rollback_upgrade : decision.item.upgrade_request;
        if (!upgrade) return;
        try {
            setBusyId(decision.item._id);
            const token = await getToken(instance);
            if (!token) return;
            const payload = { team_id: team._id, confirmation: decisionConfirmation, reason: decisionReason };
            if (decision.kind === "approve") await approve_agent_catalog_upgrade(decision.item._id, upgrade._id, payload, token);
            else if (decision.kind === "reject") await reject_agent_catalog_upgrade(decision.item._id, upgrade._id, payload, token);
            else await rollback_agent_catalog_upgrade(decision.item._id, upgrade._id, payload, token);
            showNotification(decision.kind === "approve" ? "Catalog upgrade applied" : decision.kind === "reject" ? "Catalog upgrade rejected" : "Catalog upgrade rolled back", "success");
            setDecision(null); setDecisionReason(""); setDecisionConfirmation(""); setSelectedItem(null);
            await load(); onAgentsChanged?.();
        } catch (caught) {
            showNotification(caught instanceof Error ? caught.message : "Unable to complete the Catalog action", "error");
        } finally { setBusyId(null); }
    };

    const update = async (item: AgentCatalogItem, changes: Parameters<typeof update_agent_catalog>[1]) => {
        try {
            setBusyId(item._id);
            const token = await getToken(instance);
            if (!token) return;
            await update_agent_catalog(item._id, changes, token);
            setSelectedItem(current => current?._id === item._id ? { ...current, ...changes } : current);
            showNotification("Catalog entry updated", "success");
            await load();
        } catch (caught) {
            console.error("Unable to update Agent Catalog", caught);
            showNotification("Unable to update catalog entry", "error");
        } finally {
            setBusyId(null);
        }
    };

    const initials = (name: string) => name
        .split(/\s+/)
        .filter(Boolean)
        .slice(0, 2)
        .map(value => value[0]?.toUpperCase())
        .join("") || "AI";
    const avatarColor = (name: string) => {
        const colors = ["#6C7FD8", "#B86FB0", "#7666A6", "#EF8F2F", "#668F83", "#477CC2"];
        const index = Array.from(name).reduce((sum, character) => sum + character.charCodeAt(0), 0) % colors.length;
        return colors[index];
    };

    const resetCatalogEditor = () => {
        setCatalogDraft(null);
        setEditingItem(null);
        setSummary("");
        setInstructions("");
        setTags("");
        setNewCategory("General");
        setVisibility("all_teams");
        setAllowedTeamIds([]);
    };

    const openNewSystemTemplate = () => {
        resetCatalogEditor();
        setAgentEditorOpen(true);
    };

    const openEditSystemTemplate = (item: AgentCatalogItem) => {
        if (!item.editable_agent) {
            showNotification("Only System-owned Catalog Agents can be edited here.", "error");
            return;
        }
        setEditingItem(item);
        setCatalogDraft({
            _id: `catalog-editor:${item._id}`,
            agent_name: item.editable_agent.agent_name,
            config: item.editable_agent.config,
            prompt: item.editable_agent.prompt,
            lifecycle_status: "active"
        });
        setSummary(item.summary);
        setInstructions(item.usage_instructions);
        setTags(item.tags.join(", "));
        setNewCategory(item.category);
        setVisibility(item.visibility === "selected_teams" ? "selected_teams" : "all_teams");
        setAllowedTeamIds(item.allowed_team_ids ?? []);
        setAgentEditorOpen(true);
    };

    const createSystemTemplate = async () => {
        if (!catalogDraft || !summary.trim() || !instructions.trim()) return;
        try {
            setCreating(true);
            const token = await getToken(instance);
            if (!token) return;
            const payload = {
                agent_name: catalogDraft.agent_name,
                config: catalogDraft.config,
                prompt: catalogDraft.prompt,
                summary: summary.trim(),
                usage_instructions: instructions.trim(),
                tags: tags.split(",").map(value => value.trim()).filter(Boolean),
                category: newCategory.trim() || "General",
                visibility,
                allowed_team_ids: visibility === "selected_teams" ? allowedTeamIds : []
            };
            const response = editingItem
                ? await publish_system_agent_catalog_version(editingItem._id, payload, token)
                : await create_system_agent_catalog(payload, token);
            showNotification(
                editingItem
                    ? `Catalog version ${response.version} published`
                    : "System Catalog Agent created",
                "success"
            );
            setMetadataOpen(false);
            resetCatalogEditor();
            await load();
        } catch (caught) {
            console.error("Unable to create system catalog agent", caught);
            showNotification("Unable to create System Catalog Agent", "error");
        } finally {
            setCreating(false);
        }
    };

    const archive = async () => {
        if (!archiveItem) return;
        try {
            setBusyId(archiveItem._id);
            const token = await getToken(instance);
            if (!token) return;
            await archive_agent_catalog(archiveItem._id, {
                reason: archiveReason.trim(),
                confirmation: archiveConfirmation
            }, token);
            showNotification("Catalog Agent archived", "success");
            setArchiveItem(null);
            setArchiveReason("");
            setArchiveConfirmation("");
            setSelectedItem(null);
            await load();
        } catch (caught) {
            showNotification(caught instanceof Error ? caught.message : "Unable to archive Catalog Agent", "error");
        } finally {
            setBusyId(null);
        }
    };

    return (
        <Stack spacing={2} sx={{ p: governance ? 3 : 0 }}>
            <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" alignItems={{ sm: "center" }} spacing={1}>
                <Box>
                    <Typography variant="h6">{governance ? "Agent Catalog Governance" : "Agent Catalog"}</Typography>
                    <Typography variant="body2" color="text.secondary">
                        {governance
                            ? "Create organization templates and control catalog visibility across teams."
                            : `Browse reusable Agents available to ${team?.name ?? "this team"}. Installation creates a team-local copy.`}
                    </Typography>
                </Box>
                {governance && (
                    <Button variant="contained" startIcon={<AddCircleOutlineIcon />} onClick={openNewSystemTemplate}>
                        New Catalog Agent
                    </Button>
                )}
            </Stack>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <TextField
                    fullWidth
                    size="small"
                    placeholder="Search agents..."
                    value={search}
                    onChange={event => setSearch(event.target.value)}
                    InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon color="action" /></InputAdornment> }}
                />
                <TextField select size="small" label="Category" value={category} onChange={event => setCategory(event.target.value)} sx={{ minWidth: 190 }}>
                    {categories.map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}
                </TextField>
            </Stack>
            {error && <Alert severity="error">{error}</Alert>}
            {loading ? <Box textAlign="center" py={4}><CircularProgress /></Box> : filtered.length === 0 ? (
                <Alert severity="info">No catalog Agents are available for this scope.</Alert>
            ) : (
                <Box sx={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 240px), 1fr))",
                    gap: 2
                }}>
                    {filtered.map(item => (
                        <Paper
                            key={item._id}
                            variant="outlined"
                            role="button"
                            tabIndex={0}
                            onClick={() => setSelectedItem(item)}
                            onKeyDown={event => {
                                if (event.key === "Enter" || event.key === " ") setSelectedItem(item);
                            }}
                            sx={{
                                p: 2,
                                minHeight: 310,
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
                                color={item.status !== "published" || item.update_available || item.upgrade_request ? "warning" : "success"}
                                label={item.status === "retired" ? "Retired" : item.status !== "published" ? "Unpublished" : item.upgrade_request ? "Approval pending" : item.update_available ? "Update" : item.installed ? "Installed" : "Available"}
                                sx={{ position: "absolute", top: 12, left: 12 }}
                            />
                            <IconButton
                                size="small"
                                aria-label={`Actions for ${item.name}`}
                                onClick={event => {
                                    event.stopPropagation();
                                    setMenuItem(item);
                                    setMenuAnchor(event.currentTarget);
                                }}
                                sx={{ position: "absolute", top: 8, right: 8 }}
                            >
                                <MoreHorizIcon />
                            </IconButton>
                            <Avatar
                                variant="rounded"
                                src={item.icon_data_url || undefined}
                                sx={{ width: 72, height: 72, mt: 3, mb: 2, bgcolor: avatarColor(item.name), fontSize: 28, boxShadow: 1 }}
                            >
                                {initials(item.name)}
                            </Avatar>
                            <Typography variant="h6" fontSize="1rem" fontWeight={700} sx={{ lineHeight: 1.3, minHeight: 42 }}>
                                {item.name}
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
                                {item.summary}
                            </Typography>
                            <Box sx={{ flex: 1 }} />
                            <Typography variant="caption" color="text.secondary" sx={{ mt: 2 }}>
                                By {item.created_by.name}
                            </Typography>
                            <Stack direction="row" spacing={0.5} sx={{ mt: 1 }}>
                                <Chip size="small" label={item.category} />
                                <Chip size="small" variant="outlined" label={`v${item.latest_version}`} />
                            </Stack>
                        </Paper>
                    ))}
                </Box>
            )}
            <Menu anchorEl={menuAnchor} open={Boolean(menuAnchor)} onClose={() => setMenuAnchor(null)}>
                <MenuItem onClick={() => { setSelectedItem(menuItem); setMenuAnchor(null); }}>
                    {!governance && menuItem?.installed ? "Version & rollout" : "View details"}
                </MenuItem>
                {!governance && canInstall && menuItem && !menuItem.installed && (
                    <MenuItem onClick={() => { void install(menuItem); setMenuAnchor(null); }}>Install for {team?.name}</MenuItem>
                )}
                {!governance && canInstall && menuItem?.update_available && !menuItem.upgrade_request && (
                    <MenuItem onClick={() => { void reviewUpgrade(menuItem); setMenuAnchor(null); }}>Review upgrade</MenuItem>
                )}
                {governance && menuItem && (
                    [
                        menuItem.publisher_type === "system" && menuItem.status !== "retired" && (
                            <MenuItem key="edit" onClick={() => { openEditSystemTemplate(menuItem); setMenuAnchor(null); }}>Edit and publish new version</MenuItem>
                        ),
                        menuItem.status !== "retired" && (
                            <MenuItem key="publish" onClick={() => { void update(menuItem, { status: menuItem.status === "published" ? "unpublished" : "published" }); setMenuAnchor(null); }}>
                                {menuItem.status === "published" ? "Unpublish" : "Publish"}
                            </MenuItem>
                        ),
                        menuItem.status !== "retired" && (
                            <MenuItem key="retire" onClick={() => {
                                setMenuAnchor(null);
                                if (window.confirm(`Retire ${menuItem.name}? Existing Team installations will continue to work, but no new installation or upgrade can start.`)) {
                                    void update(menuItem, { status: "retired" });
                                }
                            }}>Retire</MenuItem>
                        ),
                        menuItem.status !== "published" && (
                            <MenuItem key="archive" disabled={(menuItem.active_installations ?? 0) > 0} onClick={() => { setArchiveItem(menuItem); setMenuAnchor(null); }}>Archive</MenuItem>
                        )
                    ]
                )}
            </Menu>
            <Dialog open={Boolean(selectedItem)} onClose={() => setSelectedItem(null)} maxWidth="sm" fullWidth>
                <DialogTitle>{selectedItem?.name}</DialogTitle>
                <DialogContent dividers>
                    {selectedItem && <Stack spacing={2}>
                        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                            <Chip size="small" label={selectedItem.category} />
                            <Chip size="small" variant="outlined" label={`Version ${selectedItem.latest_version}`} />
                            <Chip size="small" color={selectedItem.status === "published" ? "success" : "default"} label={selectedItem.status} />
                            {selectedItem.installed && <Chip size="small" color="success" label={`Installed v${selectedItem.installed_version}`} />}
                        </Stack>
                        <Box>
                            <Typography variant="subtitle2">What this Agent does</Typography>
                            <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: "pre-wrap" }}>{selectedItem.summary}</Typography>
                        </Box>
                        <Box>
                            <Typography variant="subtitle2">How to use</Typography>
                            <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: "pre-wrap" }}>{selectedItem.usage_instructions || "No usage instructions provided."}</Typography>
                        </Box>
                        {(selectedItem.tags?.length ?? 0) > 0 && <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
                            {selectedItem.tags.map(tag => <Chip key={tag} size="small" variant="outlined" label={tag} />)}
                        </Stack>}
                        <Typography variant="body2" color="text.secondary">
                            Created by {selectedItem.created_by.name}<br />
                            Published by {selectedItem.publisher_team.name}<br />
                            Agent mode: {selectedItem.requirements.agent_mode === "agentic" ? "Agentic" : "Knowledge"}<br />
                            Model profile: {selectedItem.requirements.llm_profile_id || "system"}
                            {(selectedItem.requirements.declared_tools?.length ?? 0) > 0 ? <><br />Requires Team configuration: {selectedItem.requirements.declared_tools!.join(", ")}</> : null}
                        </Typography>
                        {!governance && selectedItem.installed && <Paper variant="outlined" sx={{ p: 2 }}>
                            <Typography variant="subtitle2">Version & rollout</Typography>
                            <Stack direction={{ xs: "column", sm: "row" }} spacing={1} mt={1} flexWrap="wrap" useFlexGap>
                                <Chip size="small" label={`Installed v${selectedItem.installed_version ?? "—"}`} />
                                <Chip size="small" variant="outlined" label={`Latest v${selectedItem.latest_version}`} />
                                <Chip
                                    size="small"
                                    color={selectedItem.upgrade_request ? "warning" : selectedItem.update_available ? "info" : "success"}
                                    label={selectedItem.upgrade_request ? "Awaiting approval" : selectedItem.update_available ? "Upgrade available" : "Up to date"}
                                />
                            </Stack>
                            <Typography variant="body2" color="text.secondary" mt={1.5}>
                                {selectedItem.upgrade_request
                                    ? `Private revision ${selectedItem.upgrade_request.revision_id.slice(0, 8)}… is prepared for v${selectedItem.upgrade_request.target_version}. Test it in Playground before approval.`
                                    : selectedItem.update_available
                                        ? "Review the three-way diff before preparing a private upgrade revision."
                                        : "No newer published Catalog version exists for this installation."}
                            </Typography>
                            {!selectedItem.rollback_available && <Typography variant="caption" color="text.secondary" display="block" mt={1}>
                                Rollback becomes available after a Catalog upgrade has been approved and applied.
                            </Typography>}
                        </Paper>}
                        {selectedItem.upgrade_request && <Alert severity="warning">
                            Upgrade v{selectedItem.upgrade_request.source_version} → v{selectedItem.upgrade_request.target_version} is awaiting explicit approval. Its private revision can be reviewed and tested in <b>Agents</b> and <b>Playground</b>. Generic Publish and Delete actions are blocked for this revision.
                        </Alert>}
                        {selectedItem.rollback_available && !selectedItem.upgrade_request && <Alert severity="info">
                            A rollback point is available for the latest applied Catalog upgrade. Rollback restores the previous Agent configuration and Team-local bindings.
                        </Alert>}
                        {governance && <>
                            <Typography variant="body2" color="text.secondary">
                                Active Team installations: {selectedItem.active_installations ?? 0}
                            </Typography>
                            <FormControl size="small">
                                <InputLabel>Visibility</InputLabel>
                                <Select
                                    label="Visibility"
                                    value={selectedItem.visibility}
                                    disabled={busyId === selectedItem._id}
                                    onChange={event => void update(selectedItem, {
                                        visibility: event.target.value as AgentCatalogItem["visibility"],
                                        allowed_team_ids: event.target.value === "selected_teams" ? (selectedItem.allowed_team_ids?.length ? selectedItem.allowed_team_ids : teams.slice(0, 1).map(value => value._id)) : []
                                    })}
                                >
                                    <MenuItem value="team" disabled={selectedItem.publisher_type === "system"}>Publisher team</MenuItem>
                                    <MenuItem value="selected_teams" disabled={teams.length === 0}>Selected teams</MenuItem>
                                    <MenuItem value="all_teams">All teams</MenuItem>
                                </Select>
                            </FormControl>
                            {selectedItem.visibility === "selected_teams" && <FormControl size="small">
                                <InputLabel>Allowed teams</InputLabel>
                                <Select multiple label="Allowed teams" value={selectedItem.allowed_team_ids ?? []} onChange={event => void update(selectedItem, { visibility: "selected_teams", allowed_team_ids: event.target.value as string[] })}>
                                    {teams.map(value => <MenuItem key={value._id} value={value._id}>{value.name}</MenuItem>)}
                                </Select>
                            </FormControl>}
                        </>}
                    </Stack>}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setSelectedItem(null)}>Close</Button>
                    {!governance && canInstall && selectedItem && (
                        <>
                            {!selectedItem.installed && <Button variant="contained" disabled={busyId === selectedItem._id} onClick={() => void install(selectedItem)}>Install</Button>}
                            {selectedItem.installed && !selectedItem.upgrade_request && <Button variant="contained" disabled={busyId === selectedItem._id || !selectedItem.update_available} onClick={() => void reviewUpgrade(selectedItem)}>Review upgrade</Button>}
                            {selectedItem.upgrade_request && <Button color="error" onClick={() => setDecision({ kind: "reject", item: selectedItem })}>Reject</Button>}
                            {selectedItem.upgrade_request && <Button variant="contained" color="warning" onClick={() => setDecision({ kind: "approve", item: selectedItem })}>Approve upgrade</Button>}
                            {selectedItem.installed && !selectedItem.upgrade_request && <Button color="warning" disabled={!selectedItem.rollback_available} onClick={() => setDecision({ kind: "rollback", item: selectedItem })}>Rollback</Button>}
                        </>
                    )}
                    {governance && selectedItem && (
                        <Stack direction="row" spacing={1}>
                            {selectedItem.publisher_type === "system" && selectedItem.status !== "retired" && (
                                <Button disabled={busyId === selectedItem._id} onClick={() => { setSelectedItem(null); openEditSystemTemplate(selectedItem); }}>Edit</Button>
                            )}
                            {selectedItem.status !== "retired" && (
                                <Button color={selectedItem.status === "published" ? "warning" : "success"} variant="contained" disabled={busyId === selectedItem._id} onClick={() => void update(selectedItem, { status: selectedItem.status === "published" ? "unpublished" : "published" })}>
                                    {selectedItem.status === "published" ? "Unpublish" : "Publish"}
                                </Button>
                            )}
                            {selectedItem.status !== "published" && (
                                <Button color="error" disabled={busyId === selectedItem._id || (selectedItem.active_installations ?? 0) > 0} onClick={() => setArchiveItem(selectedItem)}>Archive</Button>
                            )}
                        </Stack>
                    )}
                </DialogActions>
            </Dialog>
            {governance && (
                <AgentDialog
                    open={agentEditorOpen}
                    mode={editingItem ? "edit" : "new"}
                    agent={editingItem ? catalogDraft : null}
                    loading={false}
                    onClose={() => { setAgentEditorOpen(false); if (!editingItem) resetCatalogEditor(); }}
                    onSave={agent => {
                        setCatalogDraft(agent);
                        setAgentEditorOpen(false);
                        setMetadataOpen(true);
                    }}
                    availableAgents={[]}
                    templateOnly
                />
            )}
            <Dialog open={metadataOpen} onClose={() => !creating && setMetadataOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>{editingItem ? "Publish new Catalog version" : "Catalog details"}</DialogTitle>
                <DialogContent dividers>
                    <Alert severity="info" sx={{ mb: 2 }}>
                        System Catalog Agents are templates only. Team credentials, integrations and Data Groups are configured after installation.
                    </Alert>
                    <Stack spacing={2}>
                        <TextField label="Agent" value={catalogDraft?.agent_name ?? ""} disabled />
                        <TextField required label="What this Agent does" value={summary} onChange={event => setSummary(event.target.value)} multiline minRows={3} inputProps={{ maxLength: 500 }} />
                        <TextField required label="How to use" value={instructions} onChange={event => setInstructions(event.target.value)} multiline minRows={4} inputProps={{ maxLength: 4000 }} helperText="Include suitable inputs, expected output, limitations and setup required after installation." />
                        <TextField required label="Category" value={newCategory} onChange={event => setNewCategory(event.target.value)} inputProps={{ maxLength: 80 }} />
                        <TextField label="Tags" value={tags} onChange={event => setTags(event.target.value)} helperText="Comma-separated; maximum 12 tags" />
                        <TextField select label="Visibility" value={visibility} onChange={event => setVisibility(event.target.value as typeof visibility)}>
                            <MenuItem value="all_teams">All teams</MenuItem>
                            <MenuItem value="selected_teams">Selected teams</MenuItem>
                        </TextField>
                        {visibility === "selected_teams" && (
                            <FormControl>
                                <InputLabel>Allowed teams</InputLabel>
                                <Select multiple label="Allowed teams" value={allowedTeamIds} onChange={event => setAllowedTeamIds(event.target.value as string[])}>
                                    {teams.map(value => <MenuItem key={value._id} value={value._id}>{value.name}</MenuItem>)}
                                </Select>
                            </FormControl>
                        )}
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button disabled={creating} onClick={() => { setMetadataOpen(false); setAgentEditorOpen(true); }}>Back</Button>
                    <Button variant="contained" disabled={creating || !summary.trim() || !instructions.trim() || (visibility === "selected_teams" && allowedTeamIds.length === 0)} onClick={() => void createSystemTemplate()}>
                        {creating ? "Publishing…" : editingItem ? "Publish new version" : "Create and publish"}
                    </Button>
                </DialogActions>
            </Dialog>
            <Dialog open={Boolean(archiveItem)} onClose={() => !busyId && setArchiveItem(null)} maxWidth="sm" fullWidth>
                <DialogTitle>Archive Catalog Agent</DialogTitle>
                <DialogContent dividers>
                    <Stack spacing={2}>
                        <Alert severity="warning">
                            Archive removes this entry from Governance and Team browsing. Versions and audit history are retained. An Agent with active Team installations cannot be archived; retire it instead.
                        </Alert>
                        <TextField required multiline minRows={2} label="Archive reason" value={archiveReason} onChange={event => setArchiveReason(event.target.value)} inputProps={{ maxLength: 500 }} />
                        <TextField required label={`Type ARCHIVE ${archiveItem?.name ?? ""}`} value={archiveConfirmation} onChange={event => setArchiveConfirmation(event.target.value)} />
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button disabled={Boolean(busyId)} onClick={() => setArchiveItem(null)}>Cancel</Button>
                    <Button color="error" variant="contained" disabled={Boolean(busyId) || !archiveReason.trim() || archiveConfirmation !== `ARCHIVE ${archiveItem?.name ?? ""}`} onClick={() => void archive()}>Archive</Button>
                </DialogActions>
            </Dialog>
            <Dialog open={Boolean(upgradeItem && upgradePlan)} onClose={() => !busyId && setUpgradeItem(null)} maxWidth="lg" fullWidth>
                <DialogTitle>Review Catalog upgrade</DialogTitle>
                <DialogContent dividers>
                    {upgradeItem && upgradePlan && <Stack spacing={2}>
                        <Alert severity={upgradePlan.conflict_count ? "warning" : "info"}>
                            {upgradeItem.name}: v{upgradePlan.source_version} → v{upgradePlan.target_version}. {upgradePlan.change_count} changes, {upgradePlan.conflict_count} conflicts. Team-local MCP, web search, sub-agent references, and native integration bindings are preserved.
                        </Alert>
                        {upgradePlan.conflict_count > 0 && <FormControl fullWidth>
                            <InputLabel>Conflict handling</InputLabel>
                            <Select label="Conflict handling" value={conflictResolution} onChange={event => setConflictResolution(event.target.value as typeof conflictResolution)}>
                                <MenuItem value="preserve_team">Keep Team changes when both sides changed</MenuItem>
                                <MenuItem value="use_catalog">Use the new Catalog value when both sides changed</MenuItem>
                            </Select>
                        </FormControl>}
                        <Typography variant="body2" color="text.secondary">
                            Preparing creates a private revision only. The active Agent remains unchanged until an authorized manager reviews, tests, and explicitly approves it.
                        </Typography>
                        <Box sx={{ maxHeight: 430, overflow: "auto", border: "1px solid", borderColor: "divider", borderRadius: 1 }}>
                            {upgradePlan.diff.map((row, index) => <Box key={`${row.path}-${index}`} sx={{ p: 1.5, borderBottom: "1px solid", borderColor: "divider" }}>
                                <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" gap={1}>
                                    <Typography fontFamily="monospace" fontWeight={700} sx={{ overflowWrap: "anywhere" }}>{row.path}</Typography>
                                    <Chip size="small" color={row.status === "conflict" ? "warning" : row.status === "preserved_team_binding" ? "info" : "default"} label={row.status.replaceAll("_", " ")} />
                                </Stack>
                                {row.status !== "preserved_team_binding" && <Box display="grid" gridTemplateColumns={{ xs: "1fr", md: "repeat(3, 1fr)" }} gap={1} mt={1}>
                                    {["Installed baseline", "Current Team Agent", "Catalog target"].map((label, valueIndex) => <Paper key={label} variant="outlined" sx={{ p: 1 }}><Typography variant="caption" color="text.secondary">{label}</Typography><Typography variant="body2" sx={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: 120, overflow: "auto" }}>{[row.base, row.current, row.target][valueIndex]}</Typography></Paper>)}
                                </Box>}
                            </Box>)}
                        </Box>
                    </Stack>}
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setUpgradeItem(null)} disabled={Boolean(busyId)}>Cancel</Button>
                    <Button variant="contained" onClick={() => void prepareUpgrade()} disabled={Boolean(busyId) || !upgradePlan}>Prepare private revision</Button>
                </DialogActions>
            </Dialog>
            <Dialog open={Boolean(decision)} onClose={() => !busyId && setDecision(null)} maxWidth="sm" fullWidth>
                <DialogTitle>{decision?.kind === "approve" ? "Approve Catalog upgrade" : decision?.kind === "reject" ? "Reject Catalog upgrade" : "Rollback Catalog upgrade"}</DialogTitle>
                <DialogContent dividers>
                    <Stack spacing={2}>
                        <Alert severity={decision?.kind === "approve" ? "warning" : "error"}>
                            {decision?.kind === "approve"
                                ? "Approval atomically promotes the reviewed private revision while retaining the stable Active Agent ID and Team-local bindings."
                                : decision?.kind === "reject"
                                    ? "Rejecting removes only the upgrade revision. The Active Agent remains unchanged."
                                    : "Rollback restores the pre-upgrade Agent configuration and binding snapshot. Runs already completed are not changed."}
                        </Alert>
                        <TextField required multiline minRows={2} label="Decision reason" value={decisionReason} onChange={event => setDecisionReason(event.target.value)} inputProps={{ maxLength: 500 }} />
                        <TextField required label={`Type ${expectedDecisionConfirmation()}`} value={decisionConfirmation} onChange={event => setDecisionConfirmation(event.target.value)} />
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setDecision(null)} disabled={Boolean(busyId)}>Cancel</Button>
                    <Button color={decision?.kind === "approve" ? "warning" : "error"} variant="contained" onClick={() => void submitDecision()} disabled={Boolean(busyId) || !decisionReason.trim() || decisionConfirmation !== expectedDecisionConfirmation()}>
                        {decision?.kind === "approve" ? "Approve and apply" : decision?.kind === "reject" ? "Reject upgrade" : "Rollback"}
                    </Button>
                </DialogActions>
            </Dialog>
        </Stack>
    );
}
