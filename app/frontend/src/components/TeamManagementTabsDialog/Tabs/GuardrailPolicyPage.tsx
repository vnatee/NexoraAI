import { useEffect, useState } from "react";
import { useMsal } from "@azure/msal-react";
import {
    Alert,
    Box,
    Button,
    Chip,
    CircularProgress,
    Divider,
    FormControlLabel,
    MenuItem,
    Paper,
    Stack,
    Switch,
    TextField,
    Typography
} from "@mui/material";

import { compileGuardrailRule, getGuardrailSettings, testGuardrailRule, updateGuardrailSettings } from "../../../api";
import { AgentGuardrailPolicy, ContextGuardrailRule, ContextGuardrailTestResult, TeamProfile } from "../../../api/models";
import { getToken } from "../../../authConfig";

const DEFAULT_POLICY: AgentGuardrailPolicy = {
    enabled: true,
    max_input_chars: 20000,
    prompt_injection_action: "block",
    sensitive_input_action: "block",
    sensitive_output_action: "redact",
    pii_input_action: "block",
    pii_output_action: "redact",
    content_safety_input_action: "block",
    content_safety_output_action: "block",
    blocked_phrases: [],
    context_rules: []
};

interface Props {
    team: TeamProfile | null;
}

export function GuardrailPolicyPage({ team }: Props) {
    const { instance } = useMsal();
    const [policy, setPolicy] = useState<AgentGuardrailPolicy>(DEFAULT_POLICY);
    const [configured, setConfigured] = useState(false);
    const [loading, setLoading] = useState(true);
    const [saving, setSaving] = useState(false);
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [ruleName, setRuleName] = useState("");
    const [instruction, setInstruction] = useState("");
    const [compiledRule, setCompiledRule] = useState<ContextGuardrailRule | null>(null);
    const [compiling, setCompiling] = useState(false);
    const [testText, setTestText] = useState("");
    const [testDirection, setTestDirection] = useState<"input" | "output">("input");
    const [testChannel, setTestChannel] = useState("chat");
    const [testAgentMode, setTestAgentMode] = useState("knowledge");
    const [testRouteType, setTestRouteType] = useState("built_in_cloud");
    const [testResult, setTestResult] = useState<ContextGuardrailTestResult | null>(null);
    const [testing, setTesting] = useState(false);

    useEffect(() => {
        setLoading(true);
        setError("");
        void (async () => {
            try {
                const token = await getToken(instance);
                if (!token) throw new Error("Authentication required");
                const result = await getGuardrailSettings(token, team?._id);
                setPolicy({ ...DEFAULT_POLICY, ...result.policy });
                setConfigured(result.configured);
            } catch (reason: any) {
                setError(reason?.message || "Unable to load guardrail settings");
            } finally {
                setLoading(false);
            }
        })();
    }, [instance, team?._id]);

    const save = async () => {
        setSaving(true);
        setMessage("");
        setError("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication required");
            const result = await updateGuardrailSettings(policy, token, team?._id);
            setPolicy({ ...DEFAULT_POLICY, ...result.policy });
            setConfigured(true);
            setMessage(`${team ? "Team" : "System"} guardrail policy saved.`);
        } catch (reason: any) {
            setError(reason?.message || "Unable to save guardrail settings");
        } finally {
            setSaving(false);
        }
    };

    const compileRule = async () => {
        setCompiling(true);
        setError("");
        setTestResult(null);
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication required");
            const rule = await compileGuardrailRule(instruction, ruleName, token, team?._id);
            setCompiledRule(rule);
            setTestChannel(rule.channels[0] ?? "chat");
            setTestAgentMode(rule.agent_modes[0] ?? "knowledge");
            setTestRouteType(rule.route_types[0] ?? "built_in_cloud");
        } catch (reason: any) {
            setCompiledRule(null);
            setError(reason?.message || "Unable to compile Guardrail rule");
        } finally {
            setCompiling(false);
        }
    };

    const addDraftRule = () => {
        if (!compiledRule) return;
        setPolicy({
            ...policy,
            context_rules: [...(policy.context_rules ?? []), compiledRule]
        });
        setCompiledRule(null);
        setRuleName("");
        setInstruction("");
        setTestText("");
        setTestResult(null);
        setMessage("Draft rule added. Save policy to persist it; publish it when testing is complete.");
    };

    const updateRule = (ruleId: string, update: Partial<ContextGuardrailRule>) => {
        setPolicy({
            ...policy,
            context_rules: (policy.context_rules ?? []).map(rule => rule.id === ruleId ? { ...rule, ...update } : rule)
        });
    };

    const removeRule = (ruleId: string) => {
        setPolicy({ ...policy, context_rules: (policy.context_rules ?? []).filter(rule => rule.id !== ruleId) });
    };

    const testRule = async (rule: ContextGuardrailRule) => {
        setTesting(true);
        setError("");
        try {
            const token = await getToken(instance);
            if (!token) throw new Error("Authentication required");
            setTestResult(await testGuardrailRule(
                rule,
                testText,
                testDirection,
                { channel: testChannel, agent_mode: testAgentMode, route_type: testRouteType },
                token,
                team?._id
            ));
        } catch (reason: any) {
            setError(reason?.message || "Unable to test Guardrail rule");
        } finally {
            setTesting(false);
        }
    };

    const ruleSummary = (rule: ContextGuardrailRule) => {
        const selectors = [...rule.channels, ...rule.agent_modes, ...rule.route_types];
        const controls = Object.entries(rule.policy).map(([key, value]) =>
            `${key}: ${Array.isArray(value) ? value.join(", ") : value}`
        );
        if (rule.request_action !== "allow") controls.unshift(`request: ${rule.request_action}`);
        return { selectors, controls };
    };

    const inputSelect = (
        label: string,
        key: "prompt_injection_action" | "sensitive_input_action" | "pii_input_action" | "content_safety_input_action"
    ) => (
        <TextField
            select
            fullWidth
            size="small"
            label={label}
            disabled={!policy.enabled}
            value={policy[key]}
            onChange={event => setPolicy({ ...policy, [key]: event.target.value })}
        >
            <MenuItem value="block">Block</MenuItem>
            <MenuItem value="warn">Audit only</MenuItem>
            <MenuItem value="allow">Allow</MenuItem>
        </TextField>
    );

    const outputSelect = (
        label: string,
        key: "sensitive_output_action" | "pii_output_action"
    ) => (
        <TextField
            select
            fullWidth
            size="small"
            label={label}
            disabled={!policy.enabled}
            value={policy[key]}
            onChange={event => setPolicy({ ...policy, [key]: event.target.value })}
        >
            <MenuItem value="redact">Redact</MenuItem>
            <MenuItem value="block">Block response</MenuItem>
            <MenuItem value="warn">Audit only</MenuItem>
            <MenuItem value="allow">Allow</MenuItem>
        </TextField>
    );

    if (loading) return <CircularProgress size={28} />;

    return (
        <Stack spacing={2} sx={{ p: 3, overflow: "auto", height: "100%" }}>
            <Typography variant="h6">{team ? `${team.name} guardrail policy` : "System guardrail policy"}</Typography>
            <Alert severity="info">
                {team
                    ? "This Team policy is combined with the System policy. Agents may make controls stricter, but cannot weaken either policy."
                    : "This policy becomes the minimum protection for every Team and Agent. Team and Agent policies may only make it stricter."}
            </Alert>
            {!configured && <Alert severity="warning">No policy has been saved at this level yet. Agent settings currently apply.</Alert>}
            {error && <Alert severity="error">{error}</Alert>}
            {message && <Alert severity="success">{message}</Alert>}
            <Paper variant="outlined" sx={{ p: 2 }}>
                <Stack spacing={2}>
                    <FormControlLabel
                        control={<Switch checked={policy.enabled} onChange={event => setPolicy({ ...policy, enabled: event.target.checked })} />}
                        label={policy.enabled ? "Policy enabled" : "Policy disabled at this level"}
                    />
                    <TextField
                        size="small"
                        type="number"
                        label="Maximum Input Characters"
                        disabled={!policy.enabled}
                        value={policy.max_input_chars}
                        inputProps={{ min: 256, max: 200000 }}
                        onChange={event => setPolicy({ ...policy, max_input_chars: Number(event.target.value) })}
                    />
                    <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                        {inputSelect("Prompt Injection", "prompt_injection_action")}
                        {inputSelect("Secrets in Input", "sensitive_input_action")}
                        {outputSelect("Secrets in Output", "sensitive_output_action")}
                    </Stack>
                    <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                        {inputSelect("PII in Input", "pii_input_action")}
                        {outputSelect("PII in Output", "pii_output_action")}
                        {inputSelect("Unsafe Content in Input", "content_safety_input_action")}
                        <TextField
                            select
                            fullWidth
                            size="small"
                            label="Unsafe Content in Output"
                            disabled={!policy.enabled}
                            value={policy.content_safety_output_action}
                            onChange={event =>
                                setPolicy({
                                    ...policy,
                                    content_safety_output_action: event.target.value as "allow" | "warn" | "block"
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
                        disabled={!policy.enabled}
                        value={policy.blocked_phrases.join(", ")}
                        helperText="Optional literal phrases separated by commas. Matching is case-insensitive."
                        onChange={event =>
                            setPolicy({
                                ...policy,
                                blocked_phrases: event.target.value.split(",").map(value => value.trim()).filter(Boolean)
                            })
                        }
                    />
                </Stack>
            </Paper>
            <Paper variant="outlined" sx={{ p: 2 }}>
                <Stack spacing={2}>
                    <Box>
                        <Typography fontWeight={600}>Natural-language context rules</Typography>
                        <Typography variant="body2" color="text.secondary">
                            Describe a restriction in Thai or English. InsightSphere compiles only supported deterministic controls and shows the result before it can be published. The text is never appended to an Agent prompt.
                        </Typography>
                    </Box>
                    <Alert severity="info">
                        Examples: “ห้ามส่งข้อมูลส่วนบุคคลออกทางคำตอบ ให้ปิดบังข้อมูล” · “Block all requests through External API” · “ห้ามใช้ Cloud AI” · “ห้ามคำว่า &quot;Project Nightfall&quot;”
                    </Alert>
                    <TextField
                        size="small"
                        label="Rule name"
                        value={ruleName}
                        onChange={event => setRuleName(event.target.value)}
                        inputProps={{ maxLength: 120 }}
                    />
                    <TextField
                        multiline
                        minRows={3}
                        label="Plain-language instruction"
                        value={instruction}
                        onChange={event => {
                            setInstruction(event.target.value);
                            setCompiledRule(null);
                            setTestResult(null);
                        }}
                        inputProps={{ maxLength: 2000 }}
                        helperText="Unsupported or ambiguous semantic rules are rejected instead of being silently treated as enforced."
                    />
                    <Stack direction="row" justifyContent="flex-end">
                        <Button variant="outlined" disabled={compiling || !instruction.trim()} onClick={() => void compileRule()}>
                            {compiling ? "Compiling…" : "Compile & preview"}
                        </Button>
                    </Stack>
                    {compiledRule && (() => {
                        const summary = ruleSummary(compiledRule);
                        return (
                            <Stack spacing={2}>
                                <Divider />
                                <Typography fontWeight={600}>Compiled preview</Typography>
                                <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
                                    <Chip size="small" label="Draft" />
                                    {(summary.selectors.length ? summary.selectors : ["all contexts"]).map(value => <Chip key={value} size="small" variant="outlined" label={value} />)}
                                </Stack>
                                {summary.controls.map(value => <Typography key={value} variant="body2">{value}</Typography>)}
                                <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                                    <TextField select size="small" label="Test direction" value={testDirection} onChange={event => setTestDirection(event.target.value as "input" | "output")} sx={{ minWidth: 150 }}>
                                        <MenuItem value="input">Input</MenuItem>
                                        <MenuItem value="output">Output</MenuItem>
                                    </TextField>
                                    <TextField select size="small" label="Channel" value={testChannel} onChange={event => setTestChannel(event.target.value)} sx={{ minWidth: 170 }}>
                                        {(["chat", "ask", "playground", "agent_api", "external_agent_api"] as const).map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}
                                    </TextField>
                                    <TextField select size="small" label="Agent mode" value={testAgentMode} onChange={event => setTestAgentMode(event.target.value)} sx={{ minWidth: 150 }}>
                                        <MenuItem value="knowledge">knowledge</MenuItem>
                                        <MenuItem value="agentic">agentic</MenuItem>
                                    </TextField>
                                    <TextField select size="small" label="Model route" value={testRouteType} onChange={event => setTestRouteType(event.target.value)} sx={{ minWidth: 180 }}>
                                        <MenuItem value="built_in_cloud">built_in_cloud</MenuItem>
                                        <MenuItem value="external_gateway">external_gateway</MenuItem>
                                        <MenuItem value="local_private">local_private</MenuItem>
                                    </TextField>
                                </Stack>
                                <TextField size="small" multiline minRows={2} label="Test text" value={testText} onChange={event => setTestText(event.target.value)} />
                                {testResult && (
                                    <Alert severity={testResult.blocked ? "error" : testResult.redacted ? "warning" : testResult.matched ? "success" : "info"}>
                                        Matched: {testResult.matched ? "Yes" : "No"} · Blocked: {testResult.blocked ? "Yes" : "No"} · Redacted: {testResult.redacted ? "Yes" : "No"}
                                        {testResult.categories.length ? ` · Categories: ${testResult.categories.join(", ")}` : ""}
                                    </Alert>
                                )}
                                <Stack direction="row" spacing={1} justifyContent="flex-end">
                                    <Button disabled={testing} onClick={() => void testRule(compiledRule)}>{testing ? "Testing…" : "Test rule"}</Button>
                                    <Button variant="contained" onClick={addDraftRule}>Add as draft</Button>
                                </Stack>
                            </Stack>
                        );
                    })()}
                    {(policy.context_rules ?? []).length > 0 && <Divider />}
                    {(policy.context_rules ?? []).map(rule => {
                        const summary = ruleSummary(rule);
                        return (
                            <Paper key={rule.id} variant="outlined" sx={{ p: 1.5 }}>
                                <Stack spacing={1}>
                                    <Stack direction="row" alignItems="center" justifyContent="space-between" spacing={1}>
                                        <Box>
                                            <Typography fontWeight={600}>{rule.name}</Typography>
                                            <Typography variant="body2" color="text.secondary">{rule.instruction}</Typography>
                                        </Box>
                                        <Chip size="small" color={rule.status === "published" ? "success" : "default"} label={rule.status === "published" ? "Published" : "Draft"} />
                                    </Stack>
                                    <Typography variant="caption" color="text.secondary">
                                        Context: {summary.selectors.join(", ") || "all"} · Controls: {summary.controls.join("; ")}
                                    </Typography>
                                    <Stack direction="row" spacing={1} justifyContent="flex-end">
                                        <Button size="small" onClick={() => updateRule(rule.id, { status: rule.status === "published" ? "draft" : "published" })}>
                                            {rule.status === "published" ? "Mark as draft" : "Mark as published"}
                                        </Button>
                                        <Button size="small" color="error" onClick={() => removeRule(rule.id)}>Delete</Button>
                                    </Stack>
                                </Stack>
                            </Paper>
                        );
                    })}
                    {(policy.context_rules ?? []).length > 0 && (
                        <Typography variant="caption" color="text.secondary">
                            Status changes take effect only after you select Save policy.
                        </Typography>
                    )}
                </Stack>
            </Paper>
            <Stack direction="row" justifyContent="flex-end">
                <Button variant="contained" disabled={saving} onClick={() => void save()}>
                    {saving ? "Saving…" : "Save policy"}
                </Button>
            </Stack>
        </Stack>
    );
}
