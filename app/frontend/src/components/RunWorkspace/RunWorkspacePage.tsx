import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
    Alert,
    Box,
    Button,
    Chip,
    CircularProgress,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    Divider,
    LinearProgress,
    MenuItem,
    Paper,
    Stack,
    TextField,
    Typography
} from "@mui/material";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import AddIcon from "@mui/icons-material/Add";
import AutoAwesomeIcon from "@mui/icons-material/AutoAwesome";
import DownloadIcon from "@mui/icons-material/Download";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import RefreshIcon from "@mui/icons-material/Refresh";
import ReplayIcon from "@mui/icons-material/Replay";
import RuleIcon from "@mui/icons-material/Rule";
import { useMsal } from "@azure/msal-react";

import {
    createIntelligenceBriefRunApi,
    createRunVisualBriefApi,
    getRunWorkspaceApi,
    get_agent_by_team,
    getRunArtifactContentApi,
    listRunWorkspacesApi,
    retainRunWorkspaceApi,
    retryRunWorkflowTaskApi,
    reviewRunWorkspaceApi
} from "../../api/api";
import {
    Agent,
    RunWorkspace,
    RunWorkspaceDetail,
    RunWorkflowTask,
    TeamProfile
} from "../../api/models";
import { getToken } from "../../authConfig";


interface Props {
    team: TeamProfile;
}

const statusColor = (status: string): "default" | "primary" | "success" | "warning" | "error" | "info" => {
    if (["approved", "published", "succeeded", "validated"].includes(status)) return "success";
    if (["failed", "rejected"].includes(status)) return "error";
    if (["awaiting_review", "blocked"].includes(status)) return "warning";
    if (["collecting", "validating", "processing", "running", "queued"].includes(status)) return "info";
    return "default";
};

const readable = (value: string) => value.replaceAll("_", " ").replace(/\b\w/g, letter => letter.toUpperCase());

const formatDate = (value?: string | null) => {
    if (!value) return "—";
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
};

const taskProgress = (tasks: RunWorkflowTask[]) => {
    if (!tasks.length) return 0;
    return Math.round(tasks.reduce((total, task) => total + Number(task.progress_percent || 0), 0) / tasks.length);
};

export function RunWorkspacePage({ team }: Props) {
    const { instance } = useMsal();
    const [runs, setRuns] = useState<RunWorkspace[]>([]);
    const [selectedRunId, setSelectedRunId] = useState("");
    const [detail, setDetail] = useState<RunWorkspaceDetail | null>(null);
    const [status, setStatus] = useState("");
    const [loading, setLoading] = useState(false);
    const [detailLoading, setDetailLoading] = useState(false);
    const [error, setError] = useState("");
    const [reviewAction, setReviewAction] = useState<"approve" | "reject" | null>(null);
    const [reviewComment, setReviewComment] = useState("");
    const [submitting, setSubmitting] = useState(false);
    const [agents, setAgents] = useState<Agent[]>([]);
    const [createOpen, setCreateOpen] = useState(false);
    const [objective, setObjective] = useState("");
    const [instructions, setInstructions] = useState("");
    const [sourceConstraints, setSourceConstraints] = useState("");
    const [collectorAgentId, setCollectorAgentId] = useState("");
    const [analystAgentId, setAnalystAgentId] = useState("");
    const [briefEditorAgentId, setBriefEditorAgentId] = useState("");

    const loadDetail = useCallback(
        async (runId: string, silent = false) => {
            if (!runId) {
                setDetail(null);
                return;
            }
            if (!silent) setDetailLoading(true);
            setError("");
            try {
                const token = await getToken(instance);
                const nextDetail = await getRunWorkspaceApi(runId, team._id, token ?? "");
                setDetail(nextDetail);
                setRuns(current => current.map(run => run.id === nextDetail.run.id ? nextDetail.run : run));
            } catch (value) {
                setError(value instanceof Error ? value.message : "Failed to load Run Workspace");
            } finally {
                if (!silent) setDetailLoading(false);
            }
        },
        [instance, team._id]
    );

    const loadRuns = useCallback(async () => {
        setLoading(true);
        setError("");
        try {
            const token = await getToken(instance);
            const nextRuns = await listRunWorkspacesApi(team._id, token ?? "", status);
            setRuns(nextRuns);
            const nextSelected = nextRuns.some(run => run.id === selectedRunId)
                ? selectedRunId
                : nextRuns[0]?.id ?? "";
            setSelectedRunId(nextSelected);
            await loadDetail(nextSelected);
        } catch (value) {
            setError(value instanceof Error ? value.message : "Failed to load Run Workspaces");
        } finally {
            setLoading(false);
        }
    }, [instance, loadDetail, selectedRunId, status, team._id]);

    useEffect(() => {
        void loadRuns();
    }, [team._id, status]);

    useEffect(() => {
        if (
            !selectedRunId
            || !detail
            || detail.run.id !== selectedRunId
            || !["created", "collecting", "validating", "processing"].includes(detail.run.status)
        ) {
            return;
        }
        const timer = window.setInterval(() => {
            void loadDetail(selectedRunId, true);
        }, 3000);
        return () => window.clearInterval(timer);
    }, [detail, loadDetail, selectedRunId]);

    useEffect(() => {
        const loadAgents = async () => {
            try {
                const token = await getToken(instance);
                const response = await get_agent_by_team(team._id, token ?? "", false);
                setAgents(response ?? []);
            } catch (value) {
                setError(value instanceof Error ? value.message : "Failed to load Team Agents");
            }
        };
        void loadAgents();
    }, [instance, team._id]);

    const phases = useMemo(() => {
        const grouped = new Map<string, RunWorkflowTask[]>();
        for (const task of detail?.tasks ?? []) {
            grouped.set(task.phase, [...(grouped.get(task.phase) ?? []), task]);
        }
        return grouped;
    }, [detail?.tasks]);

    const selectRun = (runId: string) => {
        setSelectedRunId(runId);
        void loadDetail(runId);
    };

    const submitReview = async () => {
        if (!detail || !reviewAction) return;
        setSubmitting(true);
        setError("");
        try {
            const token = await getToken(instance);
            await reviewRunWorkspaceApi(
                detail.run.id,
                { team_id: team._id, action: reviewAction, comment: reviewComment },
                token ?? ""
            );
            setReviewAction(null);
            setReviewComment("");
            await loadRuns();
        } catch (value) {
            setError(value instanceof Error ? value.message : "Review could not be saved");
        } finally {
            setSubmitting(false);
        }
    };

    const retryTask = async (taskId: string) => {
        if (!detail) return;
        setSubmitting(true);
        setError("");
        try {
            const token = await getToken(instance);
            await retryRunWorkflowTaskApi(detail.run.id, taskId, team._id, token ?? "");
            await loadDetail(detail.run.id);
        } catch (value) {
            setError(value instanceof Error ? value.message : "Task could not be retried");
        } finally {
            setSubmitting(false);
        }
    };

    const retryRetention = async () => {
        if (!detail) return;
        setSubmitting(true);
        setError("");
        try {
            const token = await getToken(instance);
            await retainRunWorkspaceApi(detail.run.id, team._id, token ?? "");
            await loadRuns();
        } catch (value) {
            setError(value instanceof Error ? value.message : "Retention could not be completed");
        } finally {
            setSubmitting(false);
        }
    };

    const renderVisualBrief = async (dataItemId: string) => {
        if (!detail) return;
        setSubmitting(true);
        setError("");
        try {
            const token = await getToken(instance);
            await createRunVisualBriefApi(
                detail.run.id,
                dataItemId,
                team._id,
                token ?? ""
            );
            await loadDetail(detail.run.id);
        } catch (value) {
            setError(value instanceof Error ? value.message : "Visual Brief could not be rendered");
        } finally {
            setSubmitting(false);
        }
    };

    const openArtifact = async (
        artifactId: string,
        filename: string,
        preview: boolean
    ) => {
        if (!detail) return;
        const previewWindow = preview ? window.open("", "_blank") : null;
        if (preview && !previewWindow) {
            setError("The browser blocked the preview window. Allow pop-ups and try again.");
            return;
        }
        setSubmitting(true);
        setError("");
        try {
            const token = await getToken(instance);
            const content = await getRunArtifactContentApi(
                detail.run.id,
                artifactId,
                team._id,
                token ?? ""
            );
            const url = URL.createObjectURL(content);
            if (preview && previewWindow) {
                previewWindow.opener = null;
                previewWindow.location.href = url;
                window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
            } else {
                previewWindow?.close();
                const anchor = document.createElement("a");
                anchor.href = url;
                anchor.download = filename || "run-artifact";
                document.body.appendChild(anchor);
                anchor.click();
                anchor.remove();
                URL.revokeObjectURL(url);
            }
        } catch (value) {
            previewWindow?.close();
            setError(value instanceof Error ? value.message : "Run artifact could not be opened");
        } finally {
            setSubmitting(false);
        }
    };

    const createIntelligenceBrief = async () => {
        if (!objective.trim()) return;
        setSubmitting(true);
        setError("");
        try {
            const token = await getToken(instance);
            const run = await createIntelligenceBriefRunApi(
                {
                    team_id: team._id,
                    objective: objective.trim(),
                    instructions: instructions.trim(),
                    source_constraints: sourceConstraints
                        .split("\n")
                        .map(value => value.trim())
                        .filter(Boolean),
                    as_of: new Date().toISOString(),
                    agent_roles: {
                        collector: collectorAgentId,
                        analyst: analystAgentId,
                        brief_editor: briefEditorAgentId
                    }
                },
                token ?? ""
            );
            setCreateOpen(false);
            setObjective("");
            setInstructions("");
            setSourceConstraints("");
            setSelectedRunId(run.id);
            await loadRuns();
        } catch (value) {
            setError(value instanceof Error ? value.message : "Intelligence Brief Run could not be started");
        } finally {
            setSubmitting(false);
        }
    };

    const roleSelectionValid = Boolean(
        objective.trim()
        && collectorAgentId
        && analystAgentId
        && briefEditorAgentId
        && new Set([collectorAgentId, analystAgentId, briefEditorAgentId]).size === 3
    );

    return (
        <Stack spacing={2} sx={{ width: "100%" }}>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems={{ xs: "stretch", sm: "center" }} justifyContent="space-between">
                <Box>
                    <Typography variant="h6">Run Workspace</Typography>
                    <Typography variant="body2" color="text.secondary">
                        Track durable workflow progress, validated data, evidence, review and outputs for {team.name}.
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                        Active Runs update automatically every three seconds.
                    </Typography>
                </Box>
                <Stack direction="row" spacing={1}>
                    <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreateOpen(true)}>
                        New brief
                    </Button>
                    <TextField select size="small" label="Status" value={status} onChange={event => setStatus(event.target.value)} sx={{ minWidth: 170 }}>
                        <MenuItem value="">All statuses</MenuItem>
                        {[
                            "created",
                            "collecting",
                            "validating",
                            "processing",
                            "awaiting_review",
                            "approved",
                            "rejected",
                            "failed",
                            "published"
                        ].map(value => <MenuItem key={value} value={value}>{readable(value)}</MenuItem>)}
                    </TextField>
                    <Button variant="outlined" startIcon={<RefreshIcon />} onClick={() => void loadRuns()} disabled={loading} sx={{ minWidth: 110 }}>
                        Refresh
                    </Button>
                </Stack>
            </Stack>

            {error && <Alert severity="error">{error}</Alert>}
            {!loading && !runs.length && (
                <Alert severity="info">
                    No Run Workspaces are available yet. Runs will appear here when a workflow template or API starts one.
                </Alert>
            )}

            <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", lg: "minmax(280px, 0.8fr) minmax(0, 2fr)" }, gap: 2 }}>
                <Stack spacing={1}>
                    {loading && <LinearProgress />}
                    {runs.map(run => (
                        <Paper
                            key={run.id}
                            variant="outlined"
                            onClick={() => selectRun(run.id)}
                            sx={{
                                p: 1.5,
                                cursor: "pointer",
                                borderColor: selectedRunId === run.id ? "primary.main" : "divider",
                                bgcolor: selectedRunId === run.id ? "action.selected" : "background.paper"
                            }}
                        >
                            <Stack spacing={1}>
                                <Stack direction="row" justifyContent="space-between" gap={1} alignItems="center">
                                    <Typography fontWeight={600}>{readable(run.workflow_type)}</Typography>
                                    <Chip size="small" color={statusColor(run.status)} label={readable(run.status)} />
                                </Stack>
                                <Typography variant="caption" color="text.secondary">As of {formatDate(run.as_of)}</Typography>
                                <Typography variant="caption" color="text.secondary">Updated {formatDate(run.updated_at)}</Typography>
                            </Stack>
                        </Paper>
                    ))}
                </Stack>

                <Paper variant="outlined" sx={{ p: { xs: 1.5, md: 2 }, minHeight: 320 }}>
                    {detailLoading ? (
                        <Stack alignItems="center" justifyContent="center" sx={{ minHeight: 280 }}><CircularProgress /></Stack>
                    ) : detail ? (
                        <Stack spacing={2.5}>
                            <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" gap={1}>
                                <Box>
                                    <Typography variant="h6">{readable(detail.run.workflow_type)}</Typography>
                                    <Typography variant="body2" color="text.secondary">Run ID: {detail.run.id}</Typography>
                                </Box>
                                <Stack direction="row" spacing={1} alignItems="center">
                                    <Chip color={statusColor(detail.run.status)} label={readable(detail.run.status)} />
                                    {detail.run.status === "awaiting_review" && (
                                        <>
                                            <Button variant="outlined" color="error" onClick={() => setReviewAction("reject")}>Reject</Button>
                                            <Button variant="contained" startIcon={<CheckCircleOutlineIcon />} onClick={() => setReviewAction("approve")}>Approve</Button>
                                        </>
                                    )}
                                </Stack>
                            </Stack>

                            {detail.run.status === "approved" && detail.run.retention_class === "temporary" && (
                                <Alert
                                    severity="warning"
                                    action={<Button color="inherit" size="small" disabled={submitting} onClick={() => void retryRetention()}>Retry retention</Button>}
                                >
                                    Approval was recorded, but durable retention is still pending.
                                </Alert>
                            )}

                            <Box>
                                <Stack direction="row" justifyContent="space-between" mb={0.75}>
                                    <Typography variant="subtitle2">Overall task progress</Typography>
                                    <Typography variant="body2">{taskProgress(detail.tasks)}%</Typography>
                                </Stack>
                                <LinearProgress variant="determinate" value={taskProgress(detail.tasks)} />
                            </Box>

                            <Box>
                                <Typography variant="subtitle1" fontWeight={600} gutterBottom>Run usage & estimated cost</Typography>
                                <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(4, 1fr)" }, gap: 1 }}>
                                    {[
                                        ["Model calls", detail.usage.model_calls.toLocaleString()],
                                        ["Total tokens", detail.usage.total_tokens.toLocaleString()],
                                        ["Estimated cost", `$${detail.usage.estimated_cost_usd.toFixed(6)}`],
                                        ["Pricing coverage", `${detail.usage.pricing_coverage_percent.toFixed(2)}%`]
                                    ].map(([label, value]) => (
                                        <Paper key={label} variant="outlined" sx={{ p: 1.25 }}>
                                            <Typography variant="caption" color="text.secondary">{label}</Typography>
                                            <Typography variant="body1" fontWeight={700}>{value}</Typography>
                                        </Paper>
                                    ))}
                                </Box>
                                {detail.usage.unpriced_tokens > 0 && (
                                    <Typography variant="caption" color="warning.main">
                                        {detail.usage.unpriced_tokens.toLocaleString()} tokens do not have a matching active price.
                                    </Typography>
                                )}
                            </Box>

                            <Divider />
                            <Box>
                                <Typography variant="subtitle1" fontWeight={600} gutterBottom>Workflow timeline</Typography>
                                <Stack spacing={1.5}>
                                    {["collecting", "validating", "processing"].map(phase => (
                                        <Box key={phase}>
                                            <Typography variant="overline" color="text.secondary">{readable(phase)}</Typography>
                                            <Stack spacing={0.75}>
                                                {(phases.get(phase) ?? []).map(task => (
                                                    <Paper key={task.id} variant="outlined" sx={{ p: 1.25 }}>
                                                        <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" gap={1}>
                                                            <Box>
                                                                <Typography variant="body2" fontWeight={600}>{readable(task.task_key)}</Typography>
                                                                <Typography variant="caption" color="text.secondary">
                                                                    {readable(task.task_type)} · Attempt {task.attempt}/{task.max_attempts}
                                                                </Typography>
                                                                {task.instruction && (
                                                                    <Typography
                                                                        variant="caption"
                                                                        color="text.secondary"
                                                                        title={task.instruction}
                                                                        sx={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden", mt: 0.25 }}
                                                                    >
                                                                        {task.instruction}
                                                                    </Typography>
                                                                )}
                                                            </Box>
                                                            <Stack direction="row" spacing={1} alignItems="center">
                                                                <Chip size="small" color={statusColor(task.status)} label={readable(task.status)} />
                                                                {task.status === "failed" && task.attempt < task.max_attempts && (
                                                                    <Button size="small" startIcon={<ReplayIcon />} disabled={submitting} onClick={() => void retryTask(task.id)}>Retry</Button>
                                                                )}
                                                            </Stack>
                                                        </Stack>
                                                        {task.status === "running" && <LinearProgress variant="determinate" value={task.progress_percent} sx={{ mt: 1 }} />}
                                                        {task.error && <Alert severity="error" sx={{ mt: 1 }}>{task.error.message} ({task.error.code})</Alert>}
                                                    </Paper>
                                                ))}
                                                {!(phases.get(phase) ?? []).length && <Typography variant="caption" color="text.secondary">No tasks in this phase.</Typography>}
                                            </Stack>
                                        </Box>
                                    ))}
                                </Stack>
                            </Box>

                            <Divider />
                            <Box>
                                <Typography variant="subtitle1" fontWeight={600} gutterBottom>Structured data & evidence</Typography>
                                {!detail.data_items.length ? <Typography variant="body2" color="text.secondary">No structured data has been produced.</Typography> : (
                                    <Stack spacing={1}>
                                        {detail.data_items.map(item => (
                                            <Paper key={item.id} variant="outlined" sx={{ p: 1.25 }}>
                                                <Stack direction="row" justifyContent="space-between" gap={1} alignItems="center">
                                                    <Box>
                                                        <Typography variant="body2" fontWeight={600}>{readable(item.item_type)}</Typography>
                                                        <Typography variant="caption" color="text.secondary">{item.schema_id} v{item.schema_version}</Typography>
                                                    </Box>
                                                    <Chip size="small" color={statusColor(item.status)} label={readable(item.status)} />
                                                </Stack>
                                                {item.item_type === "visual_brief" && item.status === "validated" && (
                                                    <Button
                                                        size="small"
                                                        startIcon={<AutoAwesomeIcon />}
                                                        disabled={submitting}
                                                        onClick={() => void renderVisualBrief(item.id)}
                                                        sx={{ mt: 1 }}
                                                    >
                                                        Render visual brief
                                                    </Button>
                                                )}
                                                {item.payload !== undefined && (
                                                    <Box component="pre" sx={{ mt: 1, mb: 0, p: 1, borderRadius: 1, bgcolor: "action.hover", maxHeight: 220, overflow: "auto", fontSize: 12, whiteSpace: "pre-wrap" }}>
                                                        {JSON.stringify(item.payload, null, 2)}
                                                    </Box>
                                                )}
                                            </Paper>
                                        ))}
                                    </Stack>
                                )}
                            </Box>

                            <Divider />
                            <Box>
                                <Typography variant="subtitle1" fontWeight={600} gutterBottom>Outputs & artifacts</Typography>
                                {!detail.artifacts.length ? <Typography variant="body2" color="text.secondary">No artifacts have been registered.</Typography> : (
                                    <Stack spacing={1}>
                                        {detail.artifacts.map(artifact => (
                                            <Paper key={artifact.id} variant="outlined" sx={{ p: 1.25 }}>
                                                <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" gap={1}>
                                                    <Box>
                                                        <Typography variant="body2" fontWeight={600}>{artifact.filename}</Typography>
                                                        <Typography variant="caption" color="text.secondary">{readable(artifact.artifact_type)} · {artifact.content_type} · {(artifact.size / 1024).toFixed(1)} KB</Typography>
                                                    </Box>
                                                    <Stack direction="row" spacing={0.5} alignItems="center">
                                                        <Chip size="small" label={readable(artifact.direction)} />
                                                        {artifact.content_type.toLowerCase().startsWith("text/html") && (
                                                            <Button
                                                                size="small"
                                                                startIcon={<OpenInNewIcon />}
                                                                disabled={submitting}
                                                                onClick={() => void openArtifact(artifact.id, artifact.filename, true)}
                                                            >
                                                                Preview
                                                            </Button>
                                                        )}
                                                        <Button
                                                            size="small"
                                                            startIcon={<DownloadIcon />}
                                                            disabled={submitting}
                                                            onClick={() => void openArtifact(artifact.id, artifact.filename, false)}
                                                        >
                                                            Download
                                                        </Button>
                                                    </Stack>
                                                </Stack>
                                            </Paper>
                                        ))}
                                    </Stack>
                                )}
                            </Box>

                            {detail.run.review && (
                                <Alert icon={<RuleIcon />} severity={detail.run.review.action === "approve" ? "success" : "warning"}>
                                    {readable(detail.run.review.action)} by {detail.run.review.reviewer_id} on {formatDate(detail.run.review.reviewed_at)}
                                    {detail.run.review.comment ? ` — ${detail.run.review.comment}` : ""}
                                </Alert>
                            )}
                        </Stack>
                    ) : (
                        <Typography color="text.secondary">Select a Run Workspace to inspect its progress.</Typography>
                    )}
                </Paper>
            </Box>

            <Dialog open={reviewAction !== null} onClose={() => !submitting && setReviewAction(null)} fullWidth maxWidth="sm">
                <DialogTitle>{reviewAction === "approve" ? "Approve Run Workspace" : "Reject Run Workspace"}</DialogTitle>
                <DialogContent>
                    <Stack spacing={2} sx={{ pt: 1 }}>
                        <Typography variant="body2" color="text.secondary">
                            Approval retains the Run data and artifacts. Rejection records a required reason; correct the source, Agent or configuration, then start a new Run.
                        </Typography>
                        <TextField
                            label={reviewAction === "reject" ? "Rejection reason" : "Review comment"}
                            value={reviewComment}
                            onChange={event => setReviewComment(event.target.value)}
                            required={reviewAction === "reject"}
                            multiline
                            minRows={3}
                            inputProps={{ maxLength: 2000 }}
                        />
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setReviewAction(null)} disabled={submitting}>Cancel</Button>
                    <Button
                        variant="contained"
                        color={reviewAction === "reject" ? "error" : "primary"}
                        onClick={() => void submitReview()}
                        disabled={submitting || (reviewAction === "reject" && !reviewComment.trim())}
                    >
                        {submitting ? "Saving…" : reviewAction === "approve" ? "Approve" : "Reject"}
                    </Button>
                </DialogActions>
            </Dialog>

            <Dialog open={createOpen} onClose={() => !submitting && setCreateOpen(false)} fullWidth maxWidth="md">
                <DialogTitle>Start Intelligence Brief Run</DialogTitle>
                <DialogContent>
                    <Stack spacing={2} sx={{ pt: 1 }}>
                        <Alert severity="info">
                            Assign three Active Agents with different responsibilities. Integrations and Knowledge configured on each Agent are used during its task.
                        </Alert>
                        <TextField
                            label="Objective"
                            value={objective}
                            onChange={event => setObjective(event.target.value)}
                            required
                            multiline
                            minRows={3}
                            inputProps={{ maxLength: 4000 }}
                            helperText="Describe the information to collect and the outcome needed."
                        />
                        <TextField
                            label="Additional instructions"
                            value={instructions}
                            onChange={event => setInstructions(event.target.value)}
                            multiline
                            minRows={2}
                            inputProps={{ maxLength: 4000 }}
                        />
                        <TextField
                            label="Source constraints"
                            value={sourceConstraints}
                            onChange={event => setSourceConstraints(event.target.value)}
                            multiline
                            minRows={2}
                            helperText="Optional. Enter one allowed source, domain or constraint per line."
                        />
                        {[
                            ["Collector Agent", collectorAgentId, setCollectorAgentId],
                            ["Analyst Agent", analystAgentId, setAnalystAgentId],
                            ["Brief Editor Agent", briefEditorAgentId, setBriefEditorAgentId]
                        ].map(([label, value, setter]) => (
                            <TextField
                                key={String(label)}
                                select
                                label={String(label)}
                                value={String(value)}
                                onChange={event => (setter as React.Dispatch<React.SetStateAction<string>>)(event.target.value)}
                                required
                            >
                                {agents.map(agent => (
                                    <MenuItem key={agent._id} value={agent._id}>{agent.agent_name}</MenuItem>
                                ))}
                            </TextField>
                        ))}
                        {agents.length < 3 && (
                            <Alert severity="warning">
                                This workflow needs at least three different Active Agents. Create and test them in Agent Management first.
                            </Alert>
                        )}
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setCreateOpen(false)} disabled={submitting}>Cancel</Button>
                    <Button variant="contained" disabled={submitting || !roleSelectionValid} onClick={() => void createIntelligenceBrief()}>
                        {submitting ? "Starting…" : "Start Run"}
                    </Button>
                </DialogActions>
            </Dialog>
        </Stack>
    );
}
