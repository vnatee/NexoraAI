const BACKEND_URI = "";

import {
    ChatAppResponse,
    ChatAppResponseOrError,
    ChatAppRequest,
    Config,
    SimpleAPIResponse,
    HistoryListApiResponse,
    HistoryApiResponse,
    UserProfile,
    RoleDetail,
    GroupDetail,
    GroupPrompt,
    FeedbackPayload,
    AgentConfig,
    AIGatewayConformanceReport,
    AIGatewaySettings,
    AIGatewaySettingsPayload,
    PrivateLLMInventory,
    PrivateLLMReadiness,
    PrivateLLMDeployPayload,
    PrivateLLMModel,
    PrivateLLMModelAction,
    PrivateLLMModelTestResult,
    PrivateLLMCatalogModel,
    PrivateLLMCatalogSpec,
    PrivateLLMModelPreflight,
    PrivateLLMRollout,
    PrivateLLMSettings,
    PrivateLLMSettingsPayload,
    LLMProviderPayload,
    ManagedLLMProvider,
    EmbeddingProfilePayload,
    EmbeddingProfileSettings,
    EmbeddingReindexPlan,
    EmbeddingReindexRun,
    EmbeddingCollectionCompatibility,
    ManagedEmbeddingProfile,
    ManagedMCPServer,
    MCPServerPayload,
    IntegrationConnectionSummary,
    SystemHealthSnapshot,
    SystemOperationEventsResponse,
    OperationalAlertPolicy,
    OperationalAlertsResponse,
    LicenseStatusResponse,
    NamedUserSeatsResponse,
    AgentAuditEvent,
    AgentRun,
    AgentRunsResponse,
    RunWorkspace,
    RunWorkspaceDetail,
    RunWorkflowTask,
    RunArtifact,
    AgentCatalogItem,
    AgentCatalogUpgradePlan,
    Agent,
    AgentPlaygroundResponse,
    UsagePriceProfile,
    UsagePriceProfilePayload,
    UsageAutomationConfig,
    UsageAutomationHistory,
    UsageAutomationPolicy,
    UsageAutomationPolicyPayload,
    ChargebackResponse,
    ChargebackSettings,
    ChargebackFxRate,
    User,
    RegisterUserPayload,
    Prompt,
    DatabaseConnection,
    MailEmailConfig,
    IngestionJob,
    ChatAttachmentInput,
    ChatDocumentAttachment,
    PreparedAudioInput,
    EffectiveAccessResponse,
    AuthenticationSettings,
    OIDCProvider,
    OIDCProviderPayload,
    SAMLProvider,
    SAMLProviderPayload,
    IdentityManagementResponse,
    AgentGuardrailPolicy,
    ContextGuardrailRule,
    ContextGuardrailTestResult,
    UsageQuotaPolicy,
    UsageQuotaSettingsResponse,
    GuardrailSettingsResponse,
    ChatHistoryRetentionSettingsResponse,
    AgentInvocationKeyOptions,
    AgentInvocationKeyCreatePayload,
    AgentInvocationKeyCreatedResponse,
    EvidenceMatrixJob,
    DataGroupContentItem
} from "./models";
import type { KnowledgeMetadataProfile } from "./models";
import { useLogin, getToken, isUsingAppServicesLogin } from "../authConfig";

export async function getHeaders(idToken: string | undefined): Promise<Record<string, string>> {
    if (idToken?.startsWith("nx_local_") || idToken?.startsWith("nx_oidc_") || idToken?.startsWith("nx_saml_")) {
        return { Authorization: `Bearer ${idToken}` };
    }
    // If using login and not using app services, add the id token of the logged in account as the authorization
    if (useLogin && !isUsingAppServicesLogin) {
        if (idToken) {
            return { Authorization: `Bearer ${idToken}` };
        }
    }

    return {};
}

export async function exportEvidenceMatrixXlsxApi(
    rows: Record<string, string>[],
    idToken: string | undefined
): Promise<Blob> {
    const response = await fetch("/evidence-matrix/export.xlsx", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ rows })
    });
    if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || "Unable to export Evidence Matrix");
    }
    return response.blob();
}

async function evidenceMatrixJobResponse(response: Response): Promise<EvidenceMatrixJob> {
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || `Evidence Matrix job failed (${response.status})`);
    return payload.job as EvidenceMatrixJob;
}

export async function runEvidenceMatrixJobApi(
    mode: "ask" | "chat",
    request: ChatAppRequest,
    idToken: string | undefined,
    onProgress?: (job: EvidenceMatrixJob) => void,
    signal?: AbortSignal
): Promise<ChatAppResponse> {
    const headers = { ...(await getHeaders(idToken)), "Content-Type": "application/json" };
    let job = await evidenceMatrixJobResponse(
        await fetch("/evidence-matrix/jobs", {
            method: "POST",
            headers,
            body: JSON.stringify({ mode, request }),
            signal
        })
    );
    onProgress?.(job);
    const deadline = Date.now() + 15 * 60 * 1000;
    while (job.status === "queued" || job.status === "running") {
        if (Date.now() >= deadline) throw new Error("Evidence Matrix evaluation is still running. Try again shortly.");
        await new Promise(resolve => window.setTimeout(resolve, 1000));
        job = await evidenceMatrixJobResponse(
            await fetch(`/evidence-matrix/jobs/${encodeURIComponent(job.id)}`, {
                headers: await getHeaders(idToken),
                cache: "no-store",
                signal
            })
        );
        onProgress?.(job);
    }
    if (job.status === "failed" || !job.result) {
        throw new Error(job.error?.message || "Evidence Matrix evaluation failed");
    }
    return job.result;
}

export async function getAuthenticationSettings(idToken: string): Promise<AuthenticationSettings> {
    const response = await fetch("/admin/auth-settings", { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load authentication settings");
    return data;
}

export async function updateAuthenticationSettings(
    settings: Partial<AuthenticationSettings> & { client_secret?: string },
    idToken: string
): Promise<AuthenticationSettings> {
    const response = await fetch("/admin/auth-settings", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(settings)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to save authentication settings");
    return data;
}

export async function resetAuthenticationSettings(idToken: string): Promise<void> {
    const response = await fetch("/admin/auth-settings", {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to restore environment settings");
}

export async function testOidcAuthenticationSettings(
    issuer: string,
    idToken: string
): Promise<{ success: boolean; issuer: string }> {
    const response = await fetch("/admin/auth-settings/oidc/test", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ issuer })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to validate OIDC discovery");
    return data;
}

export async function listOidcProviders(idToken: string): Promise<OIDCProvider[]> {
    const response = await fetch("/admin/oidc-providers", { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load OIDC connections");
    return data.providers || [];
}

export async function createOidcProvider(payload: OIDCProviderPayload, idToken: string): Promise<OIDCProvider> {
    const response = await fetch("/admin/oidc-providers", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to create OIDC connection");
    return data;
}

export async function updateOidcProvider(providerId: string, payload: OIDCProviderPayload, idToken: string): Promise<OIDCProvider> {
    const response = await fetch(`/admin/oidc-providers/${encodeURIComponent(providerId)}`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to update OIDC connection");
    return data;
}

export async function deleteOidcProvider(providerId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/oidc-providers/${encodeURIComponent(providerId)}`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to delete OIDC connection");
}

export async function listSamlProviders(idToken: string): Promise<SAMLProvider[]> {
    const response = await fetch("/admin/saml-providers", { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load SAML connections");
    return data.providers || [];
}

export async function createSamlProvider(payload: SAMLProviderPayload, idToken: string): Promise<SAMLProvider> {
    const response = await fetch("/admin/saml-providers", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to create SAML connection");
    return data;
}

export async function updateSamlProvider(providerId: string, payload: SAMLProviderPayload, idToken: string): Promise<SAMLProvider> {
    const response = await fetch(`/admin/saml-providers/${encodeURIComponent(providerId)}`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to update SAML connection");
    return data;
}

export async function testSamlProvider(payload: SAMLProviderPayload & { id?: string }, idToken: string): Promise<{ success: boolean; acs_url: string; metadata_url: string }> {
    const response = await fetch("/admin/saml-providers/test", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to validate SAML connection");
    return data;
}

export async function deleteSamlProvider(providerId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/saml-providers/${encodeURIComponent(providerId)}`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to delete SAML connection");
}

export async function getIdentityManagement(idToken: string): Promise<IdentityManagementResponse> {
    const response = await fetch("/admin/auth-identities", { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load identity links");
    return data;
}

export async function approveIdentityLink(requestId: string, userId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/auth-identities/requests/${encodeURIComponent(requestId)}/approve`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ user_id: userId })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to approve identity link");
}

export async function rejectIdentityLink(requestId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/auth-identities/requests/${encodeURIComponent(requestId)}/reject`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to reject identity link");
}

export async function unlinkOidcIdentity(identityId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/auth-identities/${encodeURIComponent(identityId)}`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to unlink identity");
}

export async function getGuardrailSettings(
    idToken: string,
    teamId?: string
): Promise<GuardrailSettingsResponse> {
    const path = teamId
        ? `/teams/${encodeURIComponent(teamId)}/guardrail-settings`
        : "/admin/guardrail-settings";
    const response = await fetch(path, { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load guardrail settings");
    return data;
}

export async function updateGuardrailSettings(
    policy: AgentGuardrailPolicy,
    idToken: string,
    teamId?: string
): Promise<GuardrailSettingsResponse> {
    const path = teamId
        ? `/teams/${encodeURIComponent(teamId)}/guardrail-settings`
        : "/admin/guardrail-settings";
    const response = await fetch(path, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(policy)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to save guardrail settings");
    return data;
}

export async function compileGuardrailRule(
    instruction: string,
    name: string,
    idToken: string,
    teamId?: string
): Promise<ContextGuardrailRule> {
    const path = teamId
        ? `/teams/${encodeURIComponent(teamId)}/guardrail-rules/compile`
        : "/admin/guardrail-rules/compile";
    const response = await fetch(path, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ instruction, name })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to compile Guardrail rule");
    return data.rule;
}

export async function testGuardrailRule(
    rule: ContextGuardrailRule,
    sampleText: string,
    direction: "input" | "output",
    context: { channel: string; agent_mode: string; route_type: string },
    idToken: string,
    teamId?: string
): Promise<ContextGuardrailTestResult> {
    const path = teamId
        ? `/teams/${encodeURIComponent(teamId)}/guardrail-rules/test`
        : "/admin/guardrail-rules/test";
    const response = await fetch(path, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ rule, sample_text: sampleText, direction, context })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to test Guardrail rule");
    return data;
}

export async function getChatHistoryRetentionSettings(
    idToken: string,
    teamId?: string
): Promise<ChatHistoryRetentionSettingsResponse> {
    const path = teamId
        ? `/teams/${encodeURIComponent(teamId)}/chat-history-retention`
        : "/admin/chat-history-retention";
    const response = await fetch(path, { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load chat history retention settings");
    return data;
}

export async function updateChatHistoryRetentionSettings(
    retentionDays: number,
    idToken: string,
    teamId?: string
): Promise<ChatHistoryRetentionSettingsResponse> {
    const path = teamId
        ? `/teams/${encodeURIComponent(teamId)}/chat-history-retention`
        : "/admin/chat-history-retention";
    const response = await fetch(path, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ retention_days: retentionDays })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to save chat history retention settings");
    return data;
}

export async function getQuotaSettings(idToken: string, teamId?: string): Promise<UsageQuotaSettingsResponse> {
    const path = teamId ? `/teams/${encodeURIComponent(teamId)}/quota-settings` : "/admin/quota-settings";
    const response = await fetch(path, { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load quota settings");
    return data;
}

export async function updateQuotaSettings(policy: UsageQuotaPolicy, idToken: string, teamId?: string): Promise<UsageQuotaSettingsResponse> {
    const path = teamId ? `/teams/${encodeURIComponent(teamId)}/quota-settings` : "/admin/quota-settings";
    const response = await fetch(path, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(policy)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to save quota settings");
    return data;
}

export async function getUserQuotaSettings(idToken: string, userId: string): Promise<UsageQuotaSettingsResponse> {
    const response = await fetch(`/admin/users/${encodeURIComponent(userId)}/quota-settings`, { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load user quota settings");
    return data;
}

export async function updateUserQuotaSettings(policy: UsageQuotaPolicy, idToken: string, userId: string): Promise<UsageQuotaSettingsResponse> {
    const response = await fetch(`/admin/users/${encodeURIComponent(userId)}/quota-settings`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(policy)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to save user quota settings");
    return data;
}

export async function getTeamUserQuotaSettings(idToken: string, teamId: string, userId: string): Promise<UsageQuotaSettingsResponse> {
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/users/${encodeURIComponent(userId)}/quota-settings`, { headers: await getHeaders(idToken) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to load Team member quota settings");
    return data;
}

export async function updateTeamUserQuotaSettings(policy: UsageQuotaPolicy, idToken: string, teamId: string, userId: string): Promise<UsageQuotaSettingsResponse> {
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/users/${encodeURIComponent(userId)}/quota-settings`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(policy)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to save Team member quota settings");
    return data;
}

export async function configApi(): Promise<Config> {
    const response = await fetch(`${BACKEND_URI}/config`, {
        method: "GET"
    });

    return (await response.json()) as Config;
}

async function parseProviderAdminResponse(response: Response): Promise<any> {
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || `Provider request failed (${response.status})`);
    }
    return data;
}

export async function listEmbeddingProfilesApi(idToken: string): Promise<{ profiles: ManagedEmbeddingProfile[]; settings: EmbeddingProfileSettings }> {
    const response = await fetch("/admin/embedding-profiles", { headers: await getHeaders(idToken) });
    return parseProviderAdminResponse(response);
}

export async function createEmbeddingProfileApi(payload: EmbeddingProfilePayload, idToken: string): Promise<ManagedEmbeddingProfile> {
    const response = await fetch("/admin/embedding-profiles", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseProviderAdminResponse(response);
}

export async function updateEmbeddingProfileApi(profileId: string, payload: EmbeddingProfilePayload, idToken: string): Promise<ManagedEmbeddingProfile> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseProviderAdminResponse(response);
}

export async function deleteEmbeddingProfileApi(profileId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    await parseProviderAdminResponse(response);
}

export async function activateEmbeddingProfileApi(profileId: string, idToken: string): Promise<{ settings: EmbeddingProfileSettings }> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}/activate`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    return parseProviderAdminResponse(response);
}

export async function testEmbeddingProfileApi(profileId: string, idToken: string): Promise<{ success: boolean; model: string; dimensions: number }> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}/test`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    return parseProviderAdminResponse(response);
}

export async function completeEmbeddingReindexApi(profileId: string, idToken: string): Promise<{ settings: EmbeddingProfileSettings }> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}/reindex-complete`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    return parseProviderAdminResponse(response);
}

export async function getEmbeddingReindexPlanApi(profileId: string, idToken: string): Promise<EmbeddingReindexPlan> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}/reindex-plan`, { headers: await getHeaders(idToken) });
    return parseProviderAdminResponse(response);
}

export async function startEmbeddingReindexApi(profileId: string, confirmation: string, idToken: string): Promise<{ run: EmbeddingReindexRun }> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}/reindex`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ confirmation })
    });
    return parseProviderAdminResponse(response);
}

export async function getLatestEmbeddingReindexApi(profileId: string, idToken: string): Promise<{ run: EmbeddingReindexRun | null }> {
    const query = new URLSearchParams({ profile_id: profileId });
    const response = await fetch(`/admin/embedding-reindex-runs/latest?${query}`, { headers: await getHeaders(idToken) });
    return parseProviderAdminResponse(response);
}

export async function previewEmbeddingCollectionAdoptionApi(profileId: string, collectionName: string, idToken: string): Promise<EmbeddingCollectionCompatibility> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}/adopt-collection/preview`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ collection_name: collectionName })
    });
    return parseProviderAdminResponse(response);
}

export async function adoptEmbeddingCollectionApi(profileId: string, collectionName: string, confirmation: string, idToken: string): Promise<{ profile: ManagedEmbeddingProfile; settings: EmbeddingProfileSettings; evidence: EmbeddingCollectionCompatibility }> {
    const response = await fetch(`/admin/embedding-profiles/${profileId}/adopt-collection`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ collection_name: collectionName, confirmation })
    });
    return parseProviderAdminResponse(response);
}

export async function listLLMProvidersApi(idToken: string): Promise<ManagedLLMProvider[]> {
    const response = await fetch("/admin/llm-providers", { headers: await getHeaders(idToken) });
    const data = await parseProviderAdminResponse(response);
    return data.providers;
}

export async function getAIGatewaySettingsApi(idToken: string): Promise<AIGatewaySettings> {
    const response = await fetch("/admin/ai-gateway", { headers: await getHeaders(idToken) });
    return parseProviderAdminResponse(response);
}

export async function updateAIGatewaySettingsApi(
    payload: AIGatewaySettingsPayload,
    idToken: string
): Promise<AIGatewaySettings> {
    const response = await fetch("/admin/ai-gateway", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseProviderAdminResponse(response);
}

export async function testAIGatewayApi(idToken: string, proxyId?: string, probePrompt?: string): Promise<{ success: boolean; proxy_id: string; model_id: string }> {
    const response = await fetch("/admin/ai-gateway/test", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ model_id: proxyId || undefined, probe_prompt: probePrompt || undefined })
    });
    return parseProviderAdminResponse(response);
}

export async function runAIGatewayConformanceApi(idToken: string, modelId?: string, probePrompt?: string): Promise<AIGatewayConformanceReport> {
    const response = await fetch("/admin/ai-gateway/conformance", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ model_id: modelId || undefined, probe_prompt: probePrompt || undefined })
    });
    return parseProviderAdminResponse(response);
}

export async function getPrivateLLMSettingsApi(idToken: string): Promise<PrivateLLMSettings> {
    const response = await fetch("/admin/private-llm", { headers: await getHeaders(idToken) });
    return parseProviderAdminResponse(response);
}

export async function updatePrivateLLMSettingsApi(payload: PrivateLLMSettingsPayload, idToken: string): Promise<PrivateLLMSettings> {
    const response = await fetch("/admin/private-llm", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseProviderAdminResponse(response);
}

export async function getPrivateLLMInventoryApi(idToken: string): Promise<PrivateLLMInventory> {
    const response = await fetch("/admin/private-llm/inventory", { headers: await getHeaders(idToken) });
    return parseProviderAdminResponse(response);
}

export async function runPrivateLLMReadinessApi(idToken: string): Promise<PrivateLLMReadiness> {
    const response = await fetch("/admin/private-llm/readiness", {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    return parseProviderAdminResponse(response);
}

export async function deployPrivateLLMModelApi(
    payload: PrivateLLMDeployPayload,
    idToken: string
): Promise<PrivateLLMModel> {
    const response = await fetch("/admin/private-llm/models", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, confirmation: `deploy:${payload.name}` })
    });
    return parseProviderAdminResponse(response);
}

export async function getPrivateLLMCatalogApi(
    category: "llm" | "embedding",
    idToken: string,
    search = ""
): Promise<PrivateLLMCatalogModel[]> {
    const params = new URLSearchParams({ category });
    if (search) params.set("search", search);
    const response = await fetch(`/admin/private-llm/catalog?${params.toString()}`, { headers: await getHeaders(idToken) });
    const data = await parseProviderAdminResponse(response);
    return data.models || [];
}

export async function getPrivateLLMCatalogSpecsApi(
    modelSetId: number,
    clusterId: number,
    idToken: string
): Promise<PrivateLLMCatalogSpec[]> {
    const response = await fetch(`/admin/private-llm/catalog/${modelSetId}/specs?cluster_id=${clusterId}`, { headers: await getHeaders(idToken) });
    const data = await parseProviderAdminResponse(response);
    return data.specs || [];
}

export async function preflightPrivateLLMModelApi(
    payload: PrivateLLMDeployPayload,
    idToken: string
): Promise<PrivateLLMModelPreflight> {
    const response = await fetch("/admin/private-llm/models/preflight", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, confirmation: `deploy:${payload.name}` })
    });
    return parseProviderAdminResponse(response);
}

export async function managePrivateLLMModelApi(
    modelId: number | string,
    action: PrivateLLMModelAction,
    idToken: string,
    replicas?: number
): Promise<{ action: PrivateLLMModelAction; model_id: number | string; result: unknown }> {
    const response = await fetch(`/admin/private-llm/models/${encodeURIComponent(String(modelId))}/actions`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ action, replicas, confirmation: `${action}:${modelId}` })
    });
    return parseProviderAdminResponse(response);
}

export async function testPrivateLLMModelApi(
    modelId: number | string,
    prompt: string,
    idToken: string
): Promise<PrivateLLMModelTestResult> {
    const response = await fetch(`/admin/private-llm/models/${encodeURIComponent(String(modelId))}/test`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ prompt })
    });
    return parseProviderAdminResponse(response);
}

export async function listPrivateLLMRolloutsApi(idToken: string): Promise<PrivateLLMRollout[]> {
    const response = await fetch("/admin/private-llm/rollouts", { headers: await getHeaders(idToken) });
    const data = await parseProviderAdminResponse(response);
    return data.rollouts || [];
}

export async function createPrivateLLMRolloutApi(
    payload: { proxy_id: string; candidate_model: string; min_ready_replicas: number; min_ready_workers: number },
    idToken: string
): Promise<PrivateLLMRollout> {
    const response = await fetch("/admin/private-llm/rollouts", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseProviderAdminResponse(response);
}

export async function transitionPrivateLLMRolloutApi(
    rolloutId: string,
    action: "activate" | "rollback",
    idToken: string
): Promise<PrivateLLMRollout> {
    const response = await fetch(`/admin/private-llm/rollouts/${encodeURIComponent(rolloutId)}/${action}`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ confirmation: rolloutId })
    });
    return parseProviderAdminResponse(response);
}

export async function createLLMProviderApi(payload: LLMProviderPayload, idToken: string): Promise<ManagedLLMProvider> {
    const response = await fetch("/admin/llm-providers", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseProviderAdminResponse(response);
}

export async function updateLLMProviderApi(providerId: string, payload: LLMProviderPayload, idToken: string): Promise<ManagedLLMProvider> {
    const response = await fetch(`/admin/llm-providers/${providerId}`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseProviderAdminResponse(response);
}

export async function deleteLLMProviderApi(providerId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/llm-providers/${providerId}`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    await parseProviderAdminResponse(response);
}

export type LLMProviderTestResult = {
    success: boolean;
    model: string;
    response?: string;
    tool_capability: {
        status: "unknown" | "supported" | "unsupported";
        supports_tools: boolean | null;
        detail: string;
        checked_at?: string;
    };
    vision_capability: {
        status: "unknown" | "supported" | "unsupported";
        supports_vision: boolean | null;
        detail: string;
        checked_at?: string;
    };
};

export async function testLLMProviderApi(providerId: string, modelId: string, idToken: string): Promise<LLMProviderTestResult> {
    const response = await fetch(`/admin/llm-providers/${providerId}/test`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ model_id: modelId })
    });
    return parseProviderAdminResponse(response);
}

export async function askApi(request: ChatAppRequest, idToken: string | undefined): Promise<ChatAppResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`${BACKEND_URI}/ask`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(request)
    });

    if (response.status > 299 || !response.ok) {
        const errorResponse = await response.json().catch(() => undefined);
        throw Error(errorResponse?.error || `Request failed with status ${response.status}`);
    }
    const parsedResponse: ChatAppResponseOrError = await response.json();
    if (parsedResponse.error) {
        throw Error(parsedResponse.error);
    }

    return parsedResponse as ChatAppResponse;
}

export async function chatApi(
    request: ChatAppRequest,
    shouldStream: boolean,
    idToken: string | undefined,
    signal?: AbortSignal
): Promise<Response> {
    let url = `${BACKEND_URI}/chat`;
    if (shouldStream) {
        url += "/stream";
    }
    const headers = await getHeaders(idToken);
    return await fetch(url, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(request),
        signal
    });
}

export async function cancelChatRunApi(runId: string, idToken: string | undefined): Promise<void> {
    const response = await fetch(`${BACKEND_URI}/chat/runs/${encodeURIComponent(runId)}/cancel`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.error || `Unable to stop the response (${response.status})`);
    }
}

async function parseChatAttachmentResponse(response: Response): Promise<any> {
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(payload.error || `Document attachment request failed (${response.status})`);
    }
    return payload;
}

export async function uploadChatDocumentApi(
    file: File,
    conversationId: string,
    uploadId: string,
    agentId: string | undefined,
    idToken: string | undefined
): Promise<ChatDocumentAttachment> {
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("conversation_id", conversationId);
    form.append("upload_id", uploadId);
    if (agentId) form.append("agent_id", agentId);
    const response = await fetch(`${BACKEND_URI}/chat/attachments`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Idempotency-Key": uploadId },
        body: form
    });
    const payload = await parseChatAttachmentResponse(response);
    return payload.attachment as ChatDocumentAttachment;
}

export async function listChatDocumentsApi(
    conversationId: string,
    idToken: string | undefined
): Promise<ChatDocumentAttachment[]> {
    const query = new URLSearchParams({ conversation_id: conversationId, limit: "20" });
    const response = await fetch(`${BACKEND_URI}/chat/attachments?${query}`, {
        headers: await getHeaders(idToken)
    });
    const payload = await parseChatAttachmentResponse(response);
    return (payload.attachments || []) as ChatDocumentAttachment[];
}

export async function deleteChatDocumentApi(
    attachmentId: string,
    conversationId: string,
    idToken: string | undefined
): Promise<void> {
    const response = await fetch(`${BACKEND_URI}/chat/attachments/${encodeURIComponent(attachmentId)}`, {
        method: "DELETE",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: conversationId })
    });
    await parseChatAttachmentResponse(response);
}

export async function getSpeechApi(text: string): Promise<string | null> {
    return await fetch("/speech", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            text: text
        })
    })
        .then(response => {
            if (response.status == 200) {
                return response.blob();
            } else if (response.status == 400) {
                console.log("Speech synthesis is not enabled.");
                return null;
            } else {
                console.error("Unable to get speech synthesis.");
                return null;
            }
        })
        .then(blob => (blob ? URL.createObjectURL(blob) : null));
}

export function getCitationFilePath(citation: string): string {
    if (/^https?:\/\//i.test(citation)) return citation;
    return `${BACKEND_URI}/content/${citation}`;
}

export function getTemporaryCitationFilePath(citation: string, conversationId: string): string | undefined {
    const match = citation.match(/chat-attachment-([0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})--/i);
    if (!match) return undefined;
    const hashIndex = citation.indexOf("#");
    const hash = hashIndex >= 0 ? citation.slice(hashIndex) : "";
    const query = new URLSearchParams({ conversation_id: conversationId });
    return `${BACKEND_URI}/chat/attachments/${match[1]}/content?${query}${hash}`;
}

async function uploadErrorMessage(response: Response): Promise<string> {
    try {
        const payload = await response.json();
        if (typeof payload?.error === "string" && payload.error.trim()) return payload.error;
        if (typeof payload?.message === "string" && payload.message.trim()) return payload.message;
    } catch {
        // Reverse proxies can return an HTML or empty error body.
    }
    if (response.status === 413) return "Upload request is larger than the server limit.";
    return `Uploading files failed (${response.status} ${response.statusText})`;
}

export async function uploadFileApi(request: FormData, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/upload", {
        method: "POST",
        headers: await getHeaders(idToken),
        body: request
    });

    if (!response.ok) throw new Error(await uploadErrorMessage(response));

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function uploadGlobalFileApi(request: FormData, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/global_upload", {
        method: "POST",
        headers: await getHeaders(idToken),
        body: request
    });

    if (!response.ok) throw new Error(await uploadErrorMessage(response));

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function listIngestionJobsApi(
    idToken: string,
    filters: { scope?: "personal" | "team" | "global"; teamId?: string; limit?: number } = {}
): Promise<IngestionJob[]> {
    const query = new URLSearchParams();
    if (filters.scope) query.set("scope", filters.scope);
    if (filters.teamId) query.set("team_id", filters.teamId);
    query.set("limit", String(filters.limit ?? 10));
    const response = await fetch(`/ingestion-jobs?${query}`, { headers: await getHeaders(idToken) });
    if (!response.ok) throw new Error(`Loading ingestion jobs failed: ${response.statusText}`);
    const payload = await response.json();
    return payload.jobs ?? [];
}

export async function retryIngestionJobApi(jobId: string, idToken: string): Promise<IngestionJob> {
    const response = await fetch(`/ingestion-jobs/${jobId}/retry`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) throw new Error(`Retrying ingestion failed: ${response.statusText}`);
    const payload = await response.json();
    return payload.job;
}

export type ErrorResponse = {
    error?: string;
    status?: string;
    message?: string;
};

export type WebSourcePageError = {
    code: string;
    message: string;
};

export type WebSourceScanPage = {
    url: string;
    title: string;
    size: number;
    status: "pending" | "queued" | "indexing" | "indexed" | "failed" | "skipped";
    attempt: number;
    error?: WebSourcePageError | null;
};

export type WebSourceScanIssue = {
    url: string;
    reason: string;
};

export type WebSourceScan = {
    scan_id: string;
    status: string;
    source_url: string;
    fetch_mode: "auto" | "http" | "browser";
    browser_pages: number;
    crawl_depth: 0 | 1 | 2;
    limit_profile: "standard" | "extended";
    expires_at: string | null;
    created_at: string | null;
    started_at: string | null;
    completed_at: string | null;
    attempt: number;
    last_error: string;
    pages_found: number;
    pages_selected: number;
    pages_completed: number;
    pages_indexed: number;
    pages_failed: number;
    pages_active: number;
    progress_percent: number;
    bytes_found: number;
    pages_skipped: number;
    truncated: boolean;
    limit_reason: string | null;
    issues: WebSourceScanIssue[];
    pages: WebSourceScanPage[];
};

export async function scanWebSourceApi(
    url: string,
    idToken: string,
    team_id?: string | null,
    data_groups_id?: string[],
    crawl_depth: 0 | 1 | 2 = 1,
    limit_profile: "standard" | "extended" = "standard",
    fetch_mode: "auto" | "http" | "browser" = "auto"
): Promise<WebSourceScan> {
    const headers = await getHeaders(idToken);
    const body: Record<string, unknown> = { url, crawl_depth, limit_profile, fetch_mode };
    if (team_id) {
        body.team_id = team_id;
        body.data_groups_id = data_groups_id ?? [];
    }
    const response = await fetch("/web-source-scans", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(body)
    });
    if (!response.ok) {
        const errorData: ErrorResponse = await response.json().catch(() => ({}));
        throw new Error(errorData.error || errorData.message || `Scanning web source failed: ${response.statusText}`);
    }
    return response.json();
}

export type WebSourceIndexResponse = WebSourceScan & SimpleAPIResponse;

export async function confirmWebSourceScanApi(
    scanId: string,
    selectedUrls: string[],
    idToken: string
): Promise<WebSourceIndexResponse> {
    const response = await fetch(`/web-source-scans/${encodeURIComponent(scanId)}/confirm`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ selected_urls: selectedUrls })
    });
    if (!response.ok) {
        const errorData: ErrorResponse = await response.json().catch(() => ({}));
        throw new Error(errorData.error || errorData.message || `Indexing web source failed: ${response.statusText}`);
    }
    return response.json();
}

export async function listWebSourceScansApi(
    idToken: string,
    teamId?: string | null,
    limit = 10
): Promise<WebSourceScan[]> {
    const query = new URLSearchParams({ limit: String(limit) });
    if (teamId) query.set("team_id", teamId);
    const response = await fetch(`/web-source-scans?${query}`, {
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const errorData: ErrorResponse = await response.json().catch(() => ({}));
        throw new Error(errorData.error || errorData.message || `Loading web source jobs failed: ${response.statusText}`);
    }
    const payload = await response.json();
    return payload.jobs ?? [];
}

export async function getWebSourceScanApi(scanId: string, idToken: string): Promise<WebSourceScan> {
    const response = await fetch(`/web-source-scans/${encodeURIComponent(scanId)}`, {
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const errorData: ErrorResponse = await response.json().catch(() => ({}));
        throw new Error(errorData.error || errorData.message || `Loading web source job failed: ${response.statusText}`);
    }
    return response.json();
}

export async function retryWebSourceScanApi(scanId: string, idToken: string): Promise<WebSourceScan> {
    const response = await fetch(`/web-source-scans/${encodeURIComponent(scanId)}/retry`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const errorData: ErrorResponse = await response.json().catch(() => ({}));
        throw new Error(errorData.error || errorData.message || `Retrying web source job failed: ${response.statusText}`);
    }
    return response.json();
}

export async function cancelWebSourceScanApi(scanId: string, idToken: string): Promise<void> {
    const response = await fetch(`/web-source-scans/${encodeURIComponent(scanId)}`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    if (!response.ok && response.status !== 202) {
        const errorData: ErrorResponse = await response.json().catch(() => ({}));
        throw new Error(errorData.error || errorData.message || `Cancelling web source scan failed: ${response.statusText}`);
    }
}

export async function deleteUploadedFileApi(filename: string, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_uploaded", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ filename })
    });

    if (!response.ok) {
        throw new Error(`Deleting file failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function deleteGlobalUploadedFileApi(filename: string, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/global_delete_uploaded", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ filename })
    });

    if (!response.ok) {
        throw new Error(`Deleting file failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function listUploadedFilesApi(idToken: string): Promise<[string, number, string | null][]> {
    const response = await fetch(`/list_uploaded`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing files failed: ${response.statusText}`);
    }

    const dataResponse: [string, number, string | null][] = await response.json();
    return dataResponse;
}

export async function listUploadedGlobalFilesApi(idToken: string): Promise<Array<[string, string, string, number, string | null] | string>> {
    const response = await fetch(`/list_global_uploaded`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing files failed: ${response.statusText}`);
    }

    const dataResponse: Array<[string, string, string, number, string | null] | string> = await response.json();
    return dataResponse;
}

export async function listWebApi(idToken: string, team_id?: string | null): Promise<Array<string | [string, string[], string | null, number, 0 | 1 | 2, boolean, string | null]>> {
    const url = team_id ? `/list_web_contents?team_id=${team_id}` : `/list_web_contents`;
    const response = await fetch(url, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing webs failed: ${response.statusText}`);
    }

    const dataResponse: Array<string | [string, string[], string | null, number, 0 | 1 | 2, boolean, string | null]> = await response.json();
    return dataResponse;
}

export async function deleteWebContentApi(url: string, idToken: string, team_id?: string | null): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const body: any = { url };
    if (team_id) {
        body.team_id = team_id; // เพิ่ม gid เฉพาะถ้ามีค่า
    }
    const response = await fetch("/delete_web_content", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(body)
    });

    if (!response.ok) {
        const errorData: ErrorResponse = await response.json().catch(() => ({}));
        throw new Error(errorData.error || errorData.message || `Deleting web source failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function createUserApi(username: string, idToken: string, groups?: GroupDetail[] | null, role_id?: string | null): Promise<string> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/create_user", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ username, groups, role_id })
    });

    if (!response.ok) {
        throw new Error(`Create user failed: ${response.statusText}`);
    }

    const dataResponse: string = await response.json();
    return dataResponse;
}

export async function userDetailsApi(username: string, idToken: string): Promise<UserProfile> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/user_details", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ username })
    });

    if (!response.ok) {
        throw new Error(`Get user details failed: ${response.statusText}`);
    }

    const dataResponse: UserProfile = await response.json();
    return dataResponse;
}

export async function listRolesApi(idToken: string): Promise<RoleDetail[]> {
    const response = await fetch(`/list_roles`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing webs failed: ${response.statusText}`);
    }

    const dataResponse: RoleDetail[] = await response.json();
    return dataResponse;
}

export async function listGroupsApi(idToken: string): Promise<GroupDetail[]> {
    const response = await fetch(`/list_groups`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing webs failed: ${response.statusText}`);
    }

    const dataResponse: GroupDetail[] = await response.json();
    return dataResponse;
}

export async function createGroupApi(group_name: string, idToken: string, agent_name?: string, group_promt?: GroupPrompt): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/create_group", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ group_name, agent_name, group_promt })
    });

    if (!response.ok) {
        throw new Error(`Create group failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function updateGroupApi(
    group_id: string,
    group_name: string,
    idToken: string,
    group_promt?: GroupPrompt,
    agent_name?: string
): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/update_group", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ group_id, group_name, group_promt, agent_name })
    });

    if (!response.ok) {
        throw new Error(`Update group failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function deleteGroupApi(group_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_group", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ group_id })
    });

    if (!response.ok) {
        throw new Error(`Delete group failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function uploadGroupFileApi(request: FormData, idToken: string, gid: string): Promise<SimpleAPIResponse> {
    request.append("gid", gid);

    const headers = await getHeaders(idToken);
    if ("Content-Type" in headers) {
        delete (headers as any)["Content-Type"];
    }

    const response = await fetch("/groups_upload", {
        method: "POST",
        headers,
        body: request
    });

    if (!response.ok) throw new Error(await uploadErrorMessage(response));

    return await response.json();
}

export async function uploadTeamFileApi(request: FormData, data_groups_id: string[], team_id: string, idToken: string): Promise<SimpleAPIResponse> {
    request.append("data_groups_id", JSON.stringify(data_groups_id));
    request.append("team_id", team_id);

    const headers = await getHeaders(idToken);
    if ("Content-Type" in headers) {
        delete (headers as any)["Content-Type"];
    }

    const response = await fetch("/team_upload", {
        method: "POST",
        headers,
        body: request
    });

    if (!response.ok) throw new Error(await uploadErrorMessage(response));

    return await response.json();
}

export async function deleteTeamUploadedFileApi(filename: string, idToken: string, team_id: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/team_delete_uploaded", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ filename, team_id })
    });

    if (!response.ok) {
        throw new Error(`Deleting file failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function listUploadedteamFilesApi(team_id: string, idToken: string): Promise<Array<[string, string, string, number, string[], string | null] | string>> {
    const headers = await getHeaders(idToken);

    const response = await fetch(`/list_team_uploaded`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });

    if (!response.ok) {
        throw new Error(`Listing files failed: ${response.statusText}`);
    }

    const dataResponse: string[] = await response.json();
    return dataResponse;
}

export async function listUsersApi(idToken: string): Promise<UserProfile[]> {
    const response = await fetch(`/list_users`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing webs failed: ${response.statusText}`);
    }

    const dataResponse: UserProfile[] = await response.json();
    return dataResponse;
}

export async function getFixedPromptsApi(idToken: string | undefined): Promise<any> {
    const response = await fetch(`/fixed_prompt`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Getting fixed prompts failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function listUsageApi(idToken: string): Promise<any> {
    const response = await fetch(`/get_usage`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing usage failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export type UsageAnalyticsParams = {
    scope: "system" | "team" | "personal";
    team_id?: string;
    user_id?: string;
    agent_id?: string;
    provider?: string;
    model?: string;
    profile_id?: string;
    route_type?: string;
    agent_mode?: string;
    file_type?: string;
    document_scope?: string;
    from?: string;
    to?: string;
    bucket?: "day" | "week" | "month";
};

export async function getUsageAnalyticsApi(idToken: string, params: UsageAnalyticsParams): Promise<any> {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
        if (value) query.set(key, value);
    });
    const response = await fetch(`/usage-analytics?${query.toString()}`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.error || `Loading usage analytics failed (${response.status})`);
    }
    return response.json();
}

export async function exportUsageAnalyticsCsvApi(idToken: string, params: UsageAnalyticsParams): Promise<Blob> {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value); });
    const response = await fetch(`/usage-analytics/export.csv?${query.toString()}`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.error || `Exporting usage CSV failed (${response.status})`);
    }
    return response.blob();
}

export async function exportUsageAnalyticsXlsxApi(idToken: string, params: UsageAnalyticsParams): Promise<Blob> {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value); });
    const response = await fetch(`/usage-analytics/export.xlsx?${query.toString()}`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.error || `Exporting usage workbook failed (${response.status})`);
    }
    return response.blob();
}

export async function exportAudioUsageCsvApi(idToken: string, params: UsageAnalyticsParams): Promise<Blob> {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value); });
    const response = await fetch(`/usage-analytics/audio-export.csv?${query.toString()}`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.error || `Exporting audio usage CSV failed (${response.status})`);
    }
    return response.blob();
}

export async function listUsagePriceProfilesApi(idToken: string): Promise<UsagePriceProfile[]> {
    const response = await fetch("/usage-price-catalog", { headers: await getHeaders(idToken) });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "Loading usage prices failed");
    return payload.profiles ?? [];
}

export async function createUsagePriceProfileApi(payload: UsagePriceProfilePayload, idToken: string): Promise<UsagePriceProfile> {
    const response = await fetch("/usage-price-catalog", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Creating usage price failed");
    return data.profile;
}

export async function retireUsagePriceProfileApi(profileId: string, idToken: string): Promise<void> {
    const response = await fetch(`/usage-price-catalog/${encodeURIComponent(profileId)}/retire`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Retiring usage price failed");
}

export async function getUsageChargebackApi(idToken: string, month?: string): Promise<ChargebackResponse> {
    const query = month ? `?month=${encodeURIComponent(month)}` : "";
    const response = await fetch(`/usage-chargeback${query}`, { headers: await getHeaders(idToken) });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "Loading chargeback failed");
    return payload;
}

export async function updateUsageChargebackSettingsApi(
    payload: Omit<ChargebackSettings, "_id" | "version" | "updated_at">,
    idToken: string
): Promise<ChargebackSettings> {
    const response = await fetch("/usage-chargeback/settings", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Saving chargeback settings failed");
    return data.settings;
}

export async function createUsageChargebackFxRateApi(
    payload: { rate: number; effective_from: string; effective_to?: string | null; source_reference: string },
    idToken: string
): Promise<ChargebackFxRate> {
    const response = await fetch("/usage-chargeback/fx-rates", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Creating FX rate failed");
    return data.fx_rate;
}

export async function retireUsageChargebackFxRateApi(rateId: string, idToken: string): Promise<void> {
    const response = await fetch(`/usage-chargeback/fx-rates/${encodeURIComponent(rateId)}/retire`, {
        method: "POST", headers: await getHeaders(idToken)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Retiring FX rate failed");
}

export async function closeUsageChargebackPeriodApi(month: string, confirmation: string, idToken: string): Promise<void> {
    const response = await fetch("/usage-chargeback/periods/close", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ month, confirmation })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Closing chargeback period failed");
}

export async function voidUsageChargebackPeriodApi(
    periodId: string, reason: string, confirmation: string, idToken: string
): Promise<void> {
    const response = await fetch(`/usage-chargeback/periods/${encodeURIComponent(periodId)}/void`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ reason, confirmation })
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Voiding chargeback period failed");
}

export async function exportUsageChargebackPeriodApi(periodId: string, idToken: string): Promise<Blob> {
    const response = await fetch(`/usage-chargeback/periods/${encodeURIComponent(periodId)}/export.xlsx`, {
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || "Exporting chargeback failed");
    }
    return response.blob();
}

export async function getUsageAutomationConfigApi(idToken: string): Promise<UsageAutomationConfig> {
    const response = await fetch("/usage-automation/config", { headers: await getHeaders(idToken) });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "Loading report automation configuration failed");
    return payload;
}

export async function getUsageAutomationApi(idToken: string): Promise<UsageAutomationHistory> {
    const response = await fetch("/usage-automation/policies", { headers: await getHeaders(idToken) });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || "Loading report automation failed");
    return payload;
}

export async function saveUsageAutomationPolicyApi(
    payload: UsageAutomationPolicyPayload,
    idToken: string,
    policyId?: string
): Promise<UsageAutomationPolicy> {
    const response = await fetch(policyId ? `/usage-automation/policies/${encodeURIComponent(policyId)}` : "/usage-automation/policies", {
        method: policyId ? "PUT" : "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Saving report automation failed");
    return data.policy;
}

export async function deleteUsageAutomationPolicyApi(policyId: string, idToken: string): Promise<void> {
    const response = await fetch(`/usage-automation/policies/${encodeURIComponent(policyId)}`, {
        method: "DELETE", headers: await getHeaders(idToken)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Deleting report automation failed");
}

export async function runUsageAutomationPolicyApi(policyId: string, idToken: string): Promise<string> {
    const response = await fetch(`/usage-automation/policies/${encodeURIComponent(policyId)}/run`, {
        method: "POST", headers: await getHeaders(idToken)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Sending the report failed");
    return data.message || "Report sent";
}

export async function updateUserApi(
    user_id: string,
    username: string,
    idToken: string,
    groups?: GroupDetail[] | null,
    role_id?: string | null
): Promise<UserProfile> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/update_user", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ user_id, username, groups, role_id })
    });

    if (!response.ok) {
        throw new Error(`Update user failed: ${response.statusText}`);
    }

    const dataResponse: UserProfile = await response.json();
    return dataResponse;
}

export async function deleteUserApi(user_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_user", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ user_id })
    });

    if (!response.ok) {
        throw new Error(`Delete user failed: ${response.statusText}`);
    }

    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function postChatHistoryApi(item: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/chat_history", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(item)
    });

    if (!response.ok) {
        throw new Error(`Posting chat history failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function getChatHistoryListApi(count: number, continuationToken: string | undefined, idToken: string): Promise<HistoryListApiResponse> {
    const headers = await getHeaders(idToken);
    let url = `${BACKEND_URI}/chat_history/sessions?count=${count}`;
    if (continuationToken) {
        url += `&continuationToken=${continuationToken}`;
    }

    const response = await fetch(url.toString(), {
        method: "GET",
        headers: { ...headers, "Content-Type": "application/json" }
    });

    if (!response.ok) {
        throw new Error(`Getting chat histories failed: ${response.statusText}`);
    }

    const dataResponse: HistoryListApiResponse = await response.json();
    return dataResponse;
}

export async function getChatHistoryApi(id: string, idToken: string): Promise<HistoryApiResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/chat_history/sessions/${id}`, {
        method: "GET",
        headers: { ...headers, "Content-Type": "application/json" }
    });

    if (!response.ok) {
        throw new Error(`Getting chat history failed: ${response.statusText}`);
    }

    const dataResponse: HistoryApiResponse = await response.json();
    return dataResponse;
}

export async function deleteChatHistoryApi(id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/chat_history/sessions/${id}`, {
        method: "DELETE",
        headers: { ...headers, "Content-Type": "application/json" }
    });

    if (!response.ok) {
        throw new Error(`Deleting chat history failed: ${response.statusText}`);
    }
}

export async function createFeedbackApi(payload: FeedbackPayload, idToken: string): Promise<void> {
    try {
        const headers = await getHeaders(idToken);

        fetch(`/feedbacks`, {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        }).catch(err => console.error("feedback send error:", err));
    } catch (err) {
        console.error("feedback setup error:", err);
    }
}

export async function deleteFeedbackApi(session_state: string, answer_index: number, idToken: string): Promise<void> {
    try {
        const headers = await getHeaders(idToken);
        const query = new URLSearchParams({
            session_state,
            answer_index: String(answer_index)
        });

        fetch(`/feedbacks?${query.toString()}`, {
            method: "DELETE",
            headers
        }).catch(err => console.error("feedback delete error:", err));
    } catch (err) {
        console.error("delete setup error:", err);
    }
}

export async function listAgentsApi(idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/list_agent`, {
        method: "GET",
        headers: { ...headers, "Content-Type": "application/json" }
    });

    if (!response.ok) {
        throw new Error(`Getting agent list failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function deleteAgentApi(agent_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/deleteAgentApi`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ agent_id })
    });

    if (!response.ok) {
        throw new Error(`Deleting agent failed: ${response.statusText}`);
    }
}

export async function createAgentApi(payload: AgentConfig, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/createAgentApi`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });

    if (!response.ok) {
        let err = {};
        try {
            err = await response.json(); // <--- ดึง JSON error จริง
        } catch (_) {}

        throw {
            status: response.status,
            ...err
        };
    }

    return response.json();
}

export async function updateAgentApi(payload: AgentConfig, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/updateAgentApi`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });

    if (!response.ok) {
        let err = {};
        try {
            err = await response.json(); // <--- ดึง JSON error จริง
        } catch (_) {}

        throw {
            status: response.status,
            ...err
        };
    }

    return response.json();
}

export async function currentAgentConfig(group_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/current_agent_config`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ group_id })
    });

    if (!response.ok) {
        throw new Error(`Current agent config failed: ${response.statusText}`);
    }

    const data = await response.json();
    return data;
}

export async function feedBackPageApi(request: FormData, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/add_feedback_page", {
        method: "POST",
        headers,
        body: request
    });

    if (!response.ok) {
        throw new Error(`Feedback submission failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function listFeedback(idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/get_all_feedback_page`, {
        method: "GET",
        headers: { ...headers, "Content-Type": "application/json" }
    });

    if (!response.ok) {
        throw new Error(`get feedback list failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function limit_size(idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/limit_size_conf`, {
        method: "GET",
        headers: { ...headers, "Content-Type": "application/json" }
    });

    if (!response.ok) {
        throw new Error(`get limit size conf failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function list_doc_ai(idToken: string): Promise<any> {
    const response = await fetch(`/get_docintel_usage`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Listing usage failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function check_user_login(idToken: string): Promise<any> {
    const response = await fetch(`/check_user_login`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        const error: any = new Error("check_user_login failed");
        error.status = response.status; // ⭐ สำคัญมาก
        throw error;
    }

    return await response.json();
}

export async function get_teams(idToken: string): Promise<any> {
    const response = await fetch(`/get_all_teams`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Error: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function create_team(team_name: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/create_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_name })
    });

    if (!response.ok) {
        throw new Error(`Create team failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function delete_team(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/delete_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });

    if (!response.ok) {
        throw new Error(`Create team failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function team_detail(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/get_team_detail", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });

    if (!response.ok) {
        throw new Error(`Get team detail failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function edit_team_name(team_id: string, team_name: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/edit_team_name", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, team_name })
    });

    if (!response.ok) {
        throw new Error(`Get team detail failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function insert_team_users(team_id: string, user_id: string[], idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/insert_team_users", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, user_id })
    });

    return readJsonResponse<{ success: string }>(response, "Unable to add users to team");
}

export async function get_available_team_users(teamId: string, idToken: string): Promise<User[]> {
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/available-users`, {
        headers: await getHeaders(idToken)
    });
    const data = await readJsonResponse<{ users: User[] }>(response, "Unable to load available users");
    return data.users ?? [];
}

export async function delete_team_user(team_id: string, user_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/delete_team_user", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, user_id })
    });

    if (!response.ok) {
        throw new Error(`Delete user failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function get_all_users(idToken: string): Promise<any> {
    const response = await fetch(`/get_all_users`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Error: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function updateMyProfile(
    profile: Pick<User, "first_name" | "last_name" | "email" | "tel">,
    idToken: string
): Promise<User> {
    const response = await fetch("/auth/profile", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(profile)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to update profile");
    return data.user as User;
}

export async function getSystemBranding(): Promise<import("./models").SystemBrandingSettings> {
    const response = await fetch("/ui/branding");
    if (!response.ok) throw new Error("Unable to load system branding");
    return response.json();
}

export async function uploadSystemLogo(file: File, idToken: string): Promise<import("./models").SystemBrandingSettings> {
    const body = new FormData();
    body.append("file", file);
    const response = await fetch("/admin/ui/branding/logo", {
        method: "PUT",
        headers: await getHeaders(idToken),
        body
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to upload system logo");
    return data;
}

export async function resetSystemLogo(idToken: string): Promise<import("./models").SystemBrandingSettings> {
    const response = await fetch("/admin/ui/branding/logo", {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to reset system logo");
    return data;
}

export async function changeMyLocalPassword(
    currentPassword: string,
    newPassword: string,
    idToken: string
): Promise<{ success: boolean; reauthentication_required: boolean }> {
    const response = await fetch("/auth/local/password", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to change password");
    return data;
}

export async function get_team_users(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/get_team_users", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });

    if (!response.ok) {
        throw new Error(`get team user failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function add_users(user: User, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    if (user.local_username && user.local_password) {
        const response = await fetch("/admin/local-users", {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/json" },
            body: JSON.stringify({
                username: user.local_username,
                password: user.local_password,
                ad_email: user.ad_email,
                email: user.email,
                first_name: user.first_name,
                last_name: user.last_name,
                tel: user.tel,
                employee_id: user.employee_id,
                active: user.active
            })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || `Create local user failed (${response.status})`);
        return data;
    }
    let ad_email = user.ad_email;
    let email = user.email;
    let first_name = user.first_name;
    let last_name = user.last_name;
    let tel = user.tel;
    let employee_id = user.employee_id;

    const response = await fetch("/insert_user", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ ad_email, email, first_name, last_name, tel, employee_id })
    });

    if (!response.ok) {
        throw new Error(`get team user failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function update_user(user: User, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    let user_id = user._id;
    let ad_email = user.ad_email;
    let email = user.email;
    let first_name = user.first_name;
    let last_name = user.last_name;
    let tel = user.tel;
    let employee_id = user.employee_id;
    let active = user.active;

    const response = await fetch("/update_user", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ ad_email, email, first_name, last_name, tel, employee_id, active, user_id })
    });

    if (!response.ok) {
        throw new Error(`get team user failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function resetLocalUserPassword(userId: string, password: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/local-users/${encodeURIComponent(userId)}/password`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ password })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Unable to reset local password");
}

export async function delete_user(user_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/delete_user", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ user_id })
    });

    if (!response.ok) {
        throw new Error(`get team user failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function get_all_permission(idToken: string): Promise<any> {
    const response = await fetch(`/get_all_permissions`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Error: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse.permissions;
}

export async function get_user_permissions(user_id: string, team_id: string | null, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/get_user_permissions", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ user_id, team_id })
    });

    if (!response.ok) {
        throw new Error(`get user permission failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse.user_permissions;
}

export async function create_edit_user_permissions(
    user_id: string,
    team_id: string | null,
    permission_id: string[] | null,
    is_sys_admin: boolean,
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/create_edit_user_permissions", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ user_id, team_id, permission_id, is_sys_admin })
    });

    return readJsonResponse<{ Success: string }>(response, "Unable to save permissions");
}

export async function get_users_by_team_id(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/get_users_by_team_id", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });

    if (!response.ok) {
        throw new Error(`get user permission failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function register(team_id: string[], user: RegisterUserPayload, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    let email = user.email;
    let first_name = user.first_name;
    let last_name = user.last_name;
    let tel = user.tel;
    let employee_id = user.employee_id;

    const response = await fetch("/register", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, email, first_name, last_name, tel, employee_id })
    });

    if (!response.ok) {
        throw new Error(`register failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}
export async function approve_users(team_id: string, users: User[], idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/approve_users", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, users })
    });

    if (!response.ok) {
        throw new Error(`approve users failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function reject_users(team_id: string, users: User[], idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/reject_users", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, users })
    });

    if (!response.ok) {
        throw new Error(`reject users failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function check_waiting_approve(idToken: string): Promise<any> {
    const response = await fetch(`/check_waiting_approve`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });

    if (!response.ok) {
        throw new Error(`Error: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function create_agent(team_id: string, agent_name: string, config: AgentConfig, prompt: Prompt, idToken: string, draft = false): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/create_agent", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, agent_name, config, prompt, draft })
    });

    if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.error || `create agent failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function get_agent_by_team(team_id: string, idToken: string, include_drafts = false): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/get_agent_by_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, include_drafts })
    });

    if (!response.ok) {
        throw new Error(`get agent by team failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse.result;
}

export async function edit_agent(team_id: string, agent_id: string, agent_name: string, config: AgentConfig, prompt: Prompt, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/edit_agent", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, agent_id, agent_name, config, prompt })
    });

    if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.error || `edit agent failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function begin_agent_revision(teamId: string, agentId: string, idToken: string): Promise<{ revision: Agent; created: boolean }> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/agents/${encodeURIComponent(agentId)}/revision`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" }
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || `start Agent revision failed: ${response.statusText}`);
    return payload as { revision: Agent; created: boolean };
}

export async function publish_agent_revision(teamId: string, agentId: string, revisionId: string, idToken: string): Promise<{ agent: Agent }> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/agents/${encodeURIComponent(agentId)}/revisions/${encodeURIComponent(revisionId)}/publish`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" }
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.error || `publish Agent revision failed: ${response.statusText}`);
    return payload as { agent: Agent };
}

export async function delete_agent(team_id: string, agent_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/delete_agent", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, agent_id })
    });

    if (!response.ok) {
        throw new Error(`get agent by team failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function activate_agent_draft(team_id: string, agent_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/activate_agent_draft", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, agent_id })
    });
    if (!response.ok) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.error || `activate agent failed: ${response.statusText}`);
    }
    return await response.json();
}

export async function runAgentPlaygroundApi(
    teamId: string,
    agentId: string,
    messages: Array<{ role: "user" | "assistant"; content: string }>,
    selectedScopes: string[],
    dataGroupIds: string[],
    executionMode: "test" | "live",
    livePermission: "ask" | "full_access",
    idToken: string,
    attachmentOptions?: {
        conversationId: string;
        attachments?: ChatAttachmentInput[];
        documents?: ChatDocumentAttachment[];
        audioAttachmentIds?: string[];
        evidenceMatrix?: boolean;
        attachmentEvidenceScope?: "knowledge_only" | "uploaded_only" | "both";
        approvalConfirmation?: string;
    }
): Promise<AgentPlaygroundResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/agents/${encodeURIComponent(agentId)}/playground`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({
            usage_request_id: crypto.randomUUID(),
            messages,
            selected_scopes: selectedScopes,
            data_groups_id: dataGroupIds,
            execution_mode: executionMode,
            live_permission: livePermission,
            approval_confirmation: attachmentOptions?.approvalConfirmation,
            safe_mode: true,
            conversation_id: attachmentOptions?.conversationId,
            attachments: attachmentOptions?.attachments ?? [],
            document_attachment_ids: (attachmentOptions?.documents ?? []).map(item => item.id),
            audio_attachment_ids: attachmentOptions?.audioAttachmentIds ?? [],
            evidence_matrix: attachmentOptions?.evidenceMatrix ?? false,
            attachment_evidence_scope: attachmentOptions?.attachmentEvidenceScope
        })
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
        const error = new Error(payload?.error || `Agent Playground failed (${response.status})`) as Error & {
            diagnostics?: AgentPlaygroundResponse["diagnostics"];
        };
        if (payload?.diagnostics) error.diagnostics = payload.diagnostics;
        throw error;
    }
    return payload as AgentPlaygroundResponse;
}

export async function list_agent_catalog(idToken: string, team_id?: string): Promise<AgentCatalogItem[]> {
    const headers = await getHeaders(idToken);
    const query = team_id ? `?team_id=${encodeURIComponent(team_id)}` : "";
    const response = await fetch(`/agent-catalog${query}`, { method: "GET", headers });
    if (!response.ok) throw new Error(`list agent catalog failed: ${response.statusText}`);
    const dataResponse = await response.json();
    return dataResponse.result ?? [];
}

export async function publish_agent_catalog(
    payload: {
        team_id: string;
        agent_id: string;
        summary: string;
        usage_instructions: string;
        tags?: string[];
        category: string;
        visibility?: "team" | "selected_teams" | "all_teams";
        allowed_team_ids?: string[];
    },
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/agent-catalog/publish", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) throw new Error(`publish agent failed: ${response.statusText}`);
    return response.json();
}

export async function create_system_agent_catalog(
    payload: {
        agent_name: string;
        config: AgentConfig;
        prompt: Prompt;
        summary: string;
        usage_instructions: string;
        tags?: string[];
        category: string;
        visibility: "selected_teams" | "all_teams";
        allowed_team_ids?: string[];
    },
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/admin/agent-catalog", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) throw new Error(`create system catalog agent failed: ${response.statusText}`);
    return response.json();
}

export async function publish_system_agent_catalog_version(
    catalogItemId: string,
    payload: {
        agent_name: string;
        config: AgentConfig;
        prompt: Prompt;
        summary: string;
        usage_instructions: string;
        tags?: string[];
        category: string;
        visibility: "selected_teams" | "all_teams";
        allowed_team_ids?: string[];
    },
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/admin/agent-catalog/${encodeURIComponent(catalogItemId)}/versions`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return catalogMutation(response, "publish System Catalog Agent version");
}

export async function archive_agent_catalog(
    catalogItemId: string,
    payload: { reason: string; confirmation: string },
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/admin/agent-catalog/${encodeURIComponent(catalogItemId)}`, {
        method: "DELETE",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return catalogMutation(response, "archive Agent Catalog entry");
}

export async function install_agent_catalog(catalog_item_id: string, team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/agent-catalog/${encodeURIComponent(catalog_item_id)}/install`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });
    if (!response.ok) throw new Error(`install agent failed: ${response.statusText}`);
    return response.json();
}

async function catalogMutation(response: Response, fallback: string): Promise<any> {
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload?.error || `${fallback}: ${response.statusText}`);
    return payload;
}

export async function get_agent_catalog_upgrade_plan(catalogItemId: string, teamId: string, idToken: string): Promise<AgentCatalogUpgradePlan> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/agent-catalog/${encodeURIComponent(catalogItemId)}/upgrade-plan?team_id=${encodeURIComponent(teamId)}`, { headers });
    return catalogMutation(response, "load Agent Catalog upgrade plan") as Promise<AgentCatalogUpgradePlan>;
}

export async function prepare_agent_catalog_upgrade(
    catalogItemId: string, payload: { team_id: string; target_version: number; conflict_resolution: "preserve_team" | "use_catalog" }, idToken: string
) {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/agent-catalog/${encodeURIComponent(catalogItemId)}/upgrades`, {
        method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    return catalogMutation(response, "prepare Agent Catalog upgrade");
}

export async function approve_agent_catalog_upgrade(
    catalogItemId: string, requestId: string, payload: { team_id: string; confirmation: string; reason: string }, idToken: string
) {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/agent-catalog/${encodeURIComponent(catalogItemId)}/upgrades/${encodeURIComponent(requestId)}/approve`, {
        method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    return catalogMutation(response, "approve Agent Catalog upgrade");
}

export async function reject_agent_catalog_upgrade(
    catalogItemId: string, requestId: string, payload: { team_id: string; confirmation: string; reason: string }, idToken: string
) {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/agent-catalog/${encodeURIComponent(catalogItemId)}/upgrades/${encodeURIComponent(requestId)}/reject`, {
        method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    return catalogMutation(response, "reject Agent Catalog upgrade");
}

export async function rollback_agent_catalog_upgrade(
    catalogItemId: string, requestId: string, payload: { team_id: string; confirmation: string; reason: string }, idToken: string
) {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/agent-catalog/${encodeURIComponent(catalogItemId)}/upgrades/${encodeURIComponent(requestId)}/rollback`, {
        method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    return catalogMutation(response, "rollback Agent Catalog upgrade");
}

export async function update_agent_catalog(
    catalog_item_id: string,
    payload: Partial<Pick<AgentCatalogItem, "summary" | "usage_instructions" | "tags" | "category" | "visibility" | "status">> & { allowed_team_ids?: string[] },
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/agent-catalog/${encodeURIComponent(catalog_item_id)}`, {
        method: "PATCH",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return catalogMutation(response, "update Agent Catalog entry");
}


export async function getKnowledgeMetadataProfiles(
    teamId: string,
    idToken: string
): Promise<KnowledgeMetadataProfile[]> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/metadata-profiles`, { headers });
    if (!response.ok) throw new Error(`get metadata profiles failed: ${response.statusText}`);
    const body = await response.json();
    if (body.items) return body.items;
    return body.profiles ?? [];
}

export async function createProductKnowledgeMetadataProfile(
    teamId: string,
    idToken: string
): Promise<KnowledgeMetadataProfile> {
    const headers = await getHeaders(idToken);
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/metadata-profiles/product-knowledge`, {
        method: "POST",
        headers
    });
    if (!response.ok) throw new Error(`create metadata profile failed: ${response.statusText}`);
    const body = await response.json();
    if (body.item) return body.item;
    return body.profile;
}

export async function get_data_group_by_team(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/get_data_group_by_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });

    if (!response.ok) {
        throw new Error(`get data group by team failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse.result;
}

export async function getEffectiveAccess(
    teamId: string,
    idToken: string,
    agentId?: string | null,
    dataGroupIds?: string[],
    selectedScopes?: string[]
): Promise<EffectiveAccessResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/effective-access", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({
            team_id: teamId,
            ...(agentId ? { agent_id: agentId } : {}),
            ...(dataGroupIds ? { data_groups_id: dataGroupIds } : {}),
            ...(selectedScopes ? { selected_scopes: selectedScopes } : {})
        })
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(payload?.error || `Unable to resolve effective access (${response.status})`);
    }
    return payload as EffectiveAccessResponse;
}

export async function create_data_group(
    team_id: string,
    data_group_name: string,
    description: string,
    users_id: string[],
    access_mode: "team" | "selected_users",
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/create_data_group", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, data_group_name, description, users_id, access_mode })
    });

    const dataResponse: any = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(dataResponse?.error || `create data group failed: ${response.statusText}`);
    }
    return await dataResponse;
}

export async function edit_data_group(
    data_group_id: string,
    data_group_name: string,
    description: string,
    users_id: string[],
    access_mode: "team" | "selected_users",
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/edit_data_group", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ data_group_id, data_group_name, description, users_id, access_mode })
    });

    const dataResponse: any = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(dataResponse?.error || `edit data group failed: ${response.statusText}`);
    }
    return await dataResponse;
}

export async function getDataGroupContents(
    teamId: string,
    dataGroupId: string,
    idToken: string
): Promise<DataGroupContentItem[]> {
    const headers = await getHeaders(idToken);
    const response = await fetch(
        `/teams/${encodeURIComponent(teamId)}/data-groups/${encodeURIComponent(dataGroupId)}/contents`,
        { method: "GET", headers }
    );
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(body?.error || `get data group contents failed: ${response.statusText}`);
    }
    return body.items ?? [];
}


export async function updateDataGroupPublication(
    teamId: string,
    dataGroupId: string,
    exposure: "internal" | "external",
    publicationStatus: "not_applicable" | "draft" | "published" | "retired",
    idToken: string
): Promise<void> {
    const response = await fetch(
        `/teams/${encodeURIComponent(teamId)}/data-groups/${encodeURIComponent(dataGroupId)}/publication`,
        {
            method: "PATCH",
            headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
            body: JSON.stringify({ exposure, publication_status: publicationStatus })
        }
    );
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(result.error || "Unable to update external publication");
    }
}

export async function delete_data_group(team_id: string, data_group_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/delete_data_group", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, data_group_id })
    });

    if (!response.ok) {
        throw new Error(`delete data group failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function create_role(team_id: string, name: string, permissions_id: string[], idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/create_role", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id, name, permissions_id })
    });

    if (!response.ok) {
        throw new Error(`create role failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function edit_role(team_id: string, role_id: string, name: string, permissions_id: string[], idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/edit_role", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ role_id, team_id, name, permissions_id })
    });

    if (!response.ok) {
        throw new Error(`edit role failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function delete_role(role_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/delete_role", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ role_id })
    });

    if (!response.ok) {
        throw new Error(`delete role failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse;
}

export async function get_roles_by_team(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);

    const response = await fetch("/get_roles_by_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });

    if (!response.ok) {
        throw new Error(`get roles by team failed: ${response.statusText}`);
    }

    const dataResponse: any = await response.json();
    return await dataResponse.roles;
}

export async function get_external_apis_by_team(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/get_external_apis_by_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });
    if (!response.ok) {
        throw new Error(`get external apis failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function insert_external_api(payload: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/insert_external_api", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) {
        throw new Error(`insert external api failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function edit_external_api(payload: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/edit_external_api", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) {
        throw new Error(`edit external api failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function delete_external_api(api_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_external_api", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ api_id })
    });
    if (!response.ok) {
        const errorResponse = await response.json().catch(() => ({}));
        throw new Error(errorResponse.error || `delete external api failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function insert_agent_binding(payload: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/insert_agent_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) {
        throw new Error(`insert agent binding failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

// TODO: เปลี่ยน endpoint เมื่อได้ API จริง
export async function insert_database_binding(payload: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/insert_database_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) {
        const errorResponse = await response.json().catch(() => ({}));
        throw new Error(errorResponse.error || `insert database binding failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

// TODO: เปลี่ยน endpoint เมื่อได้ API จริง
export async function get_database_bindings_by_agent(agent_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/get_database_bindings_by_agent", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ agent_id })
    });
    if (!response.ok) {
        throw new Error(`get database bindings failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

// TODO: เปลี่ยน endpoint เมื่อได้ API จริง
export async function delete_database_binding_by_id(database_binding_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_database_binding_by_id", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ database_binding_id })
    });
    if (!response.ok) {
        throw new Error(`delete database binding failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

// TODO: เปลี่ยน endpoint เมื่อได้ API จริง
export async function toggle_database_binding_by_id(database_binding_id: string, enabled: boolean, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/toggle_database_binding_by_id", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ database_binding_id, enabled })
    });
    if (!response.ok) {
        throw new Error(`toggle database binding failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

async function parseMCPResponse(response: Response): Promise<any> {
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `MCP request failed (${response.status})`);
    return data;
}

export async function listIntegrationConnectionsApi(teamId: string, idToken: string): Promise<IntegrationConnectionSummary[]> {
    const query = new URLSearchParams({ team_id: teamId });
    const response = await fetch(`/admin/integration-connections?${query}`, { headers: await getHeaders(idToken) });
    return (await parseMCPResponse(response)).connections ?? [];
}

export async function getSystemHealthApi(idToken: string): Promise<SystemHealthSnapshot> {
    const response = await fetch("/admin/system-health", { headers: await getHeaders(idToken) });
    return readJsonResponse<SystemHealthSnapshot>(response, "Unable to load system health");
}

export async function listSystemOperationEventsApi(
    filters: { severity?: string; event_type?: string; service?: string; hours?: number; limit?: number },
    idToken: string
): Promise<SystemOperationEventsResponse> {
    const query = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== "") query.set(key, String(value));
    });
    const response = await fetch(`/admin/system-events?${query}`, { headers: await getHeaders(idToken) });
    return readJsonResponse<SystemOperationEventsResponse>(response, "Unable to load system events");
}

export async function updateSystemEventRetentionApi(retentionDays: number, idToken: string): Promise<number> {
    const response = await fetch("/admin/system-event-retention", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ retention_days: retentionDays })
    });
    const data = await readJsonResponse<{ retention_days: number }>(response, "Unable to update system event retention");
    return Number(data.retention_days);
}

export async function getOperationalAlertsApi(idToken: string): Promise<OperationalAlertsResponse> {
    const response = await fetch("/admin/operational-alerts", { headers: await getHeaders(idToken) });
    return readJsonResponse<OperationalAlertsResponse>(response, "Unable to load operational alert settings");
}

export async function updateOperationalAlertsApi(
    policy: OperationalAlertPolicy,
    idToken: string
): Promise<OperationalAlertPolicy> {
    const response = await fetch("/admin/operational-alerts", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(policy)
    });
    const data = await readJsonResponse<{ policy: OperationalAlertPolicy }>(response, "Unable to save operational alert settings");
    return data.policy;
}

export async function testOperationalAlertsApi(idToken: string): Promise<number> {
    const response = await fetch("/admin/operational-alerts/test", {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    const data = await readJsonResponse<{ success: boolean; recipient_count: number }>(response, "Unable to send operational alert test");
    return Number(data.recipient_count || 0);
}

export async function getLicenseStatusApi(idToken: string): Promise<LicenseStatusResponse> {
    const response = await fetch("/admin/license", { headers: await getHeaders(idToken) });
    return readLicenseResponse(response, "Unable to load license status");
}

export async function getNamedUserSeatsApi(idToken: string): Promise<NamedUserSeatsResponse> {
    const response = await fetch("/admin/license/seats", { headers: await getHeaders(idToken) });
    return readJsonResponse<NamedUserSeatsResponse>(response, "Unable to load Named User seats");
}

export async function updateNamedUserSeatApi(
    userId: string,
    action: "assign" | "revoke" | "transfer_bootstrap_exemption",
    idToken: string
): Promise<NamedUserSeatsResponse> {
    const response = await fetch(`/admin/license/seats/${encodeURIComponent(userId)}`, {
        method: "PUT",
        headers: await getHeaders(idToken),
        body: JSON.stringify({ action })
    });
    return readJsonResponse<NamedUserSeatsResponse>(response, "Unable to update Named User seat");
}

export async function startLicenseTrialApi(idToken: string): Promise<LicenseStatusResponse> {
    const response = await fetch("/admin/license/trial", {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    return readLicenseResponse(response, "Unable to start trial");
}

export async function importLicenseApi(licenseKey: string, idToken: string): Promise<LicenseStatusResponse> {
    const response = await fetch("/admin/license", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ license_key: licenseKey })
    });
    return readLicenseResponse(response, "Unable to import license");
}

async function readLicenseResponse(response: Response, fallback: string): Promise<LicenseStatusResponse> {
    return readJsonResponse<LicenseStatusResponse>(response, fallback);
}

async function readJsonResponse<T>(response: Response, fallback: string): Promise<T> {
    const contentType = response.headers.get("content-type") || "";
    if (!contentType.toLowerCase().includes("application/json")) {
        throw new Error(`${fallback} (HTTP ${response.status})`);
    }
    const data = await response.json() as { error?: string } & T;
    if (!response.ok) throw new Error(data.error || `${fallback} (HTTP ${response.status})`);
    return data;
}

export async function listMCPServersApi(teamId: string, idToken: string): Promise<ManagedMCPServer[]> {
    const query = new URLSearchParams({ team_id: teamId });
    const response = await fetch(`/admin/mcp-servers?${query}`, { headers: await getHeaders(idToken) });
    return (await parseMCPResponse(response)).servers;
}

export async function listAvailableMCPServersApi(teamId: string, idToken: string, agentId?: string): Promise<ManagedMCPServer[]> {
    const query = new URLSearchParams({ team_id: teamId });
    if (agentId) query.set("agent_id", agentId);
    const response = await fetch(`/mcp-servers/available?${query}`, { headers: await getHeaders(idToken) });
    return (await parseMCPResponse(response)).servers;
}

export async function createMCPServerApi(payload: MCPServerPayload, idToken: string): Promise<ManagedMCPServer> {
    const response = await fetch("/admin/mcp-servers", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseMCPResponse(response);
}

export async function updateMCPServerApi(serverId: string, payload: MCPServerPayload, idToken: string): Promise<ManagedMCPServer> {
    const response = await fetch(`/admin/mcp-servers/${serverId}`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    return parseMCPResponse(response);
}

export async function deleteMCPServerApi(serverId: string, idToken: string): Promise<void> {
    const response = await fetch(`/admin/mcp-servers/${serverId}`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    await parseMCPResponse(response);
}

export async function testMCPServerApi(serverId: string, idToken: string): Promise<{ success: boolean; blocked_tool_count?: number; tools: Array<{ name: string; description?: string }> }> {
    const response = await fetch(`/admin/mcp-servers/${serverId}/test`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    return parseMCPResponse(response);
}

export async function listAgentAuditEventsApi(
    filters: { agent_id?: string; run_id?: string; event_type?: string; status?: string; hours?: number; limit?: number },
    idToken: string
): Promise<AgentAuditEvent[]> {
    const query = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== "") query.set(key, String(value));
    });
    const response = await fetch(`/admin/agent-audit-events?${query}`, { headers: await getHeaders(idToken) });
    const data = await parseMCPResponse(response);
    return data.events ?? [];
}

export async function listAgentRunsApi(
    filters: {
        run_id?: string;
        parent_run_id?: string;
        agent_id?: string;
        actor_id?: string;
        team_id?: string;
        execution_context?: string;
        status?: string;
        hours?: number;
        limit?: number;
    },
    idToken: string
): Promise<AgentRunsResponse> {
    const query = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== "") query.set(key, String(value));
    });
    const response = await fetch(`/admin/agent-runs?${query}`, { headers: await getHeaders(idToken) });
    const data = await parseMCPResponse(response);
    return {
        runs: data.runs ?? [],
        retention_days: Number(data.retention_days ?? 90)
    };
}

export async function updateAgentAuditRetentionApi(
    retentionDays: number,
    idToken: string
): Promise<number> {
    const response = await fetch("/admin/agent-audit-retention", {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ retention_days: retentionDays })
    });
    const data = await parseMCPResponse(response);
    return Number(data.retention_days);
}

export async function listRunWorkspacesApi(
    teamId: string,
    idToken: string,
    status = ""
): Promise<RunWorkspace[]> {
    const query = new URLSearchParams({ team_id: teamId, limit: "100" });
    if (status) query.set("status", status);
    const response = await fetch(`/run-workspaces?${query}`, {
        headers: await getHeaders(idToken)
    });
    const data = await parseMCPResponse(response);
    return data.runs ?? [];
}

export async function createIntelligenceBriefRunApi(
    payload: {
        team_id: string;
        objective: string;
        instructions: string;
        source_constraints: string[];
        as_of: string;
        agent_roles: {
            collector: string;
            analyst: string;
            brief_editor: string;
        };
    },
    idToken: string
): Promise<RunWorkspace> {
    const response = await fetch("/run-workspaces/intelligence-brief", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await parseMCPResponse(response);
    return data.run;
}

export async function getRunWorkspaceApi(
    runId: string,
    teamId: string,
    idToken: string
): Promise<RunWorkspaceDetail> {
    const query = new URLSearchParams({ team_id: teamId });
    const response = await fetch(`/run-workspaces/${encodeURIComponent(runId)}?${query}`, {
        headers: await getHeaders(idToken)
    });
    return parseMCPResponse(response);
}

export async function reviewRunWorkspaceApi(
    runId: string,
    payload: { team_id: string; action: "approve" | "reject"; comment: string },
    idToken: string
): Promise<RunWorkspace> {
    const response = await fetch(`/run-workspaces/${encodeURIComponent(runId)}/review`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const data = await parseMCPResponse(response);
    return data.run;
}

export async function retryRunWorkflowTaskApi(
    runId: string,
    taskId: string,
    teamId: string,
    idToken: string
): Promise<RunWorkflowTask> {
    const response = await fetch(
        `/run-workspaces/${encodeURIComponent(runId)}/tasks/${encodeURIComponent(taskId)}/retry`,
        {
            method: "POST",
            headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
            body: JSON.stringify({ team_id: teamId })
        }
    );
    const data = await parseMCPResponse(response);
    return data.task;
}

export async function retainRunWorkspaceApi(
    runId: string,
    teamId: string,
    idToken: string
): Promise<RunWorkspace> {
    const response = await fetch(`/run-workspaces/${encodeURIComponent(runId)}/retain`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ team_id: teamId })
    });
    const data = await parseMCPResponse(response);
    return data.run;
}

export async function createRunVisualBriefApi(
    runId: string,
    dataItemId: string,
    teamId: string,
    idToken: string
): Promise<RunArtifact> {
    const response = await fetch(`/run-workspaces/${encodeURIComponent(runId)}/visual-briefs`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ team_id: teamId, data_item_id: dataItemId })
    });
    const data = await parseMCPResponse(response);
    return data.artifact;
}

export async function getRunArtifactContentApi(
    runId: string,
    artifactId: string,
    teamId: string,
    idToken: string
): Promise<Blob> {
    const query = new URLSearchParams({ team_id: teamId });
    const response = await fetch(
        `/run-workspaces/${encodeURIComponent(runId)}/artifacts/${encodeURIComponent(artifactId)}/content?${query}`,
        { headers: await getHeaders(idToken) }
    );
    if (!response.ok) {
        await parseMCPResponse(response);
        throw new Error("Run artifact could not be downloaded");
    }
    return response.blob();
}

export async function update_database_binding(payload: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/update_database_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const dataResponse: any = await response.json();
    if (!response.ok) {
        throw new Error(dataResponse.error || `update database binding failed: ${response.statusText}`);
    }
    return dataResponse;
}

export async function delete_agent_binding_by_id(agent_binding_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_agent_binding_by_id", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ agent_binding_id })
    });
    if (!response.ok) {
        throw new Error(`delete agent binding failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function toggle_agent_binding_by_id(agent_bindin_id: string, enabled: boolean, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/toggle_agent_binding_by_id", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ agent_bindin_id, enabled })
    });
    if (!response.ok) {
        throw new Error(`toggle agent binding failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function get_agent_bindings_by_agent(agent_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/get_agent_bindings_by_agent", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ agent_id })
    });
    if (!response.ok) {
        throw new Error(`get agent bindings failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function get_integrations_by_team(team_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/get_integrations_by_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });
    if (!response.ok) {
        throw new Error(`get integrations failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export type IntegrationCatalogType = "rest_api" | "database" | "mail" | "messaging" | "mcp" | "business_documents" | "web_search";

export async function assign_integration_team(
    integration_type: IntegrationCatalogType,
    integration_id: string,
    team_id: string,
    idToken: string
): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/assign_integration_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ integration_type, integration_id, team_id })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
        throw new Error(result.error || `assign integration failed: ${response.statusText}`);
    }
    return result;
}

export async function get_db_connections(team_id: string, _idToken: string): Promise<DatabaseConnection[]> {
    const headers = await getHeaders(_idToken);
    const response = await fetch("/get_database_connection_by_team", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ team_id })
    });
    if (!response.ok) {
        throw new Error(`get database connections failed: ${response.statusText}`);
    }
    const dataResponse: { result?: DatabaseConnection[]; data?: DatabaseConnection[] } | DatabaseConnection[] = await response.json();

    if (Array.isArray(dataResponse)) {
        return dataResponse;
    }

    return dataResponse.result || dataResponse.data || [];
}

export async function insert_db_connection(payload: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/insert_database_connection", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) {
        const errorResponse = await response.json().catch(() => ({}));
        throw new Error(errorResponse.error || `insert database connection failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function edit_db_connection(payload: any, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const normalizedPayload = {
        ...payload,
        database_id: payload.database_id ?? payload.connection_id
    };
    delete normalizedPayload.connection_id;

    const response = await fetch("/edit_database_connection", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(normalizedPayload)
    });
    if (!response.ok) {
        const errorResponse = await response.json().catch(() => ({}));
        throw new Error(errorResponse.error || `edit database connection failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function delete_db_connection(connection_id: string, idToken: string): Promise<any> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_database_connection", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ database_id: connection_id })
    });
    if (!response.ok) {
        const errorResponse = await response.json().catch(() => ({}));
        throw new Error(errorResponse.error || `delete database connection failed: ${response.statusText}`);
    }
    const dataResponse: any = await response.json();
    return dataResponse;
}

export async function test_db_connection(
    payload: Partial<DatabaseConnection> & { database_id?: string },
    idToken: string
): Promise<{ ok: boolean; message: string }> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/test_database_connection", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const dataResponse: { ok?: boolean; message?: string; error?: string } = await response.json();
    if (!response.ok) {
        throw new Error(dataResponse.error || `test database connection failed: ${response.statusText}`);
    }
    return { ok: dataResponse.ok === true, message: dataResponse.message || "Connection succeeded" };
}

export async function get_mail_configs(team_id: string, idToken: string, scope?: "catalog" | "system" | "team"): Promise<MailEmailConfig[]> {
    const query = new URLSearchParams({ team_id });
    if (scope) query.set("scope", scope);
    const response = await fetch(`/mail_configs?${query.toString()}`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error || `get mail configs failed: ${response.statusText}`);
    }
    const dataResponse: MailEmailConfig[] = await response.json();
    return dataResponse;
}

export async function insert_mail_config(payload: any, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/insert_mail_config", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error || `insert mail config failed: ${response.statusText}`);
    }
    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function edit_mail_config(payload: any, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/edit_mail_config", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error || `edit mail config failed: ${response.statusText}`);
    }
    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function delete_mail_config(config_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_mail_config", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ config_id })
    });
    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error || `delete mail config failed: ${response.statusText}`);
    }
    const dataResponse: SimpleAPIResponse = await response.json();
    return dataResponse;
}

export async function test_mail_connection(config_id: string, idToken: string): Promise<{ ok: boolean; message: string }> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/test_mail_connection", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ connection_id: config_id })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `test mail connection failed: ${response.statusText}`);
    return result;
}

import { PersonalMailAccount, PersonalMailProfile } from "./models";

export async function get_my_mail_profiles(team_id: string, idToken: string): Promise<PersonalMailProfile[]> {
    const response = await fetch(`/my/mail-profiles?team_id=${encodeURIComponent(team_id)}`, {
        headers: await getHeaders(idToken)
    });
    const result = await response.json().catch(() => ([]));
    if (!response.ok) throw new Error(result.error || `get personal mail profiles failed: ${response.statusText}`);
    return result;
}

export async function save_my_mail_account(
    profile_id: string,
    payload: Record<string, unknown>,
    idToken: string
): Promise<PersonalMailAccount> {
    const response = await fetch(`/my/mail-profiles/${encodeURIComponent(profile_id)}/account`, {
        method: "PUT",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `save personal mail account failed: ${response.statusText}`);
    return result;
}

export async function test_my_mail_account(
    profile_id: string,
    idToken: string
): Promise<{ ok: boolean; message: string; account: PersonalMailAccount }> {
    const response = await fetch(`/my/mail-profiles/${encodeURIComponent(profile_id)}/test`, {
        method: "POST",
        headers: await getHeaders(idToken)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `test personal mail account failed: ${response.statusText}`);
    return result;
}

export async function disconnect_my_mail_account(profile_id: string, idToken: string): Promise<void> {
    const response = await fetch(`/my/mail-profiles/${encodeURIComponent(profile_id)}/account`, {
        method: "DELETE",
        headers: await getHeaders(idToken)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `disconnect personal mail account failed: ${response.statusText}`);
}

// ─── Governed Web Search ───────────────────────────────────────────────────

import { WebSearchConnection } from "./models";

export async function get_web_search_connections(team_id: string, idToken: string): Promise<WebSearchConnection[]> {
    const response = await fetch(`/web_search_connections?team_id=${encodeURIComponent(team_id)}`, {
        headers: await getHeaders(idToken)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `get Web Search connections failed: ${response.statusText}`);
    return result;
}

export async function save_web_search_connection(payload: Record<string, unknown>, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/save_web_search_connection", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `save Web Search connection failed: ${response.statusText}`);
    return result;
}

export async function test_web_search_connection(connection_id: string, idToken: string): Promise<{ ok: boolean; message: string }> {
    const response = await fetch("/test_web_search_connection", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ connection_id })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `test Web Search connection failed: ${response.statusText}`);
    return result;
}

export async function delete_web_search_connection(connection_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/delete_web_search_connection", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ connection_id })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `delete Web Search connection failed: ${response.statusText}`);
    return result;
}


// ─── Microsoft 365 Documents / Google Workspace ────────────────────────────

import { BusinessDocumentBindingData, BusinessDocumentConnection } from "./models";

export async function get_business_document_connections(team_id: string, idToken: string): Promise<BusinessDocumentConnection[]> {
    const response = await fetch(`/business_document_connections?team_id=${encodeURIComponent(team_id)}`, {
        headers: await getHeaders(idToken)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `get document connections failed: ${response.statusText}`);
    return result;
}

export async function save_business_document_connection(payload: Record<string, unknown>, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/save_business_document_connection", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `save document connection failed: ${response.statusText}`);
    return result;
}

export async function test_business_document_connection(connection_id: string, idToken: string): Promise<{ ok: boolean; message: string }> {
    const response = await fetch("/test_business_document_connection", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ connection_id })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `test document connection failed: ${response.statusText}`);
    return result;
}

export async function delete_business_document_connection(connection_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/delete_business_document_connection", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ connection_id })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `delete document connection failed: ${response.statusText}`);
    return result;
}

export async function get_business_document_bindings(agent_id: string, idToken: string): Promise<BusinessDocumentBindingData[]> {
    const response = await fetch(`/business_document_bindings?agent_id=${encodeURIComponent(agent_id)}`, {
        headers: await getHeaders(idToken)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `get document bindings failed: ${response.statusText}`);
    return result;
}

export async function save_business_document_binding(payload: Record<string, unknown>, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/save_business_document_binding", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `save document binding failed: ${response.statusText}`);
    return result;
}

export async function delete_business_document_binding(binding_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const response = await fetch("/delete_business_document_binding", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ binding_id })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `delete document binding failed: ${response.statusText}`);
    return result;
}

// ─── Mail Binding ────────────────────────────────────────────────────────────

import { MailBindingData } from "./models";

export async function get_mail_bindings_by_agent(agent_id: string, idToken: string): Promise<MailBindingData[]> {
    const response = await fetch(`/mail_bindings?agent_id=${agent_id}`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) throw new Error(`get mail bindings failed: ${response.statusText}`);
    return response.json();
}

export async function insert_mail_binding(payload: Omit<MailBindingData, "_id">, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/insert_mail_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) throw new Error(`insert mail binding failed: ${response.statusText}`);
    return response.json();
}

export async function delete_mail_binding_by_id(binding_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_mail_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ binding_id })
    });
    if (!response.ok) throw new Error(`delete mail binding failed: ${response.statusText}`);
    return response.json();
}

export async function toggle_mail_binding_by_id(binding_id: string, enabled: boolean, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/toggle_mail_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ binding_id, enabled })
    });
    if (!response.ok) throw new Error(`toggle mail binding failed: ${response.statusText}`);
    return response.json();
}

export async function update_mail_binding(
    binding_id: string,
    payload: Omit<MailBindingData, "_id">,
    idToken: string
): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/update_mail_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ binding_id, ...payload })
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `update mail binding failed: ${response.statusText}`);
    return result;
}

export async function get_messaging_connections(team_id: string, idToken: string) {
    const response = await fetch(`/messaging_connections?team_id=${encodeURIComponent(team_id)}`, { headers: await getHeaders(idToken) });
    const result = await response.json().catch(() => []);
    if (!response.ok) throw new Error(result.error || "Failed to load messaging connections");
    return result;
}
export async function save_messaging_connection(payload: any, idToken: string) {
    const response = await fetch("/save_messaging_connection", { method: "POST", headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const result = await response.json().catch(() => ({})); if (!response.ok) throw new Error(result.error || "Failed to save messaging connection"); return result;
}
export async function test_messaging_connection(connection_id: string, idToken: string) {
    const response = await fetch("/test_messaging_connection", { method: "POST", headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" }, body: JSON.stringify({ connection_id }) });
    const result = await response.json().catch(() => ({})); if (!response.ok) throw new Error(result.error || "Messaging test failed"); return result;
}
export async function delete_messaging_connection(connection_id: string, idToken: string) {
    const response = await fetch("/delete_messaging_connection", { method: "POST", headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" }, body: JSON.stringify({ connection_id }) });
    const result = await response.json().catch(() => ({})); if (!response.ok) throw new Error(result.error || "Delete failed"); return result;
}
export async function get_messaging_bindings(agent_id: string, idToken: string) {
    const response = await fetch(`/messaging_bindings?agent_id=${encodeURIComponent(agent_id)}`, { headers: await getHeaders(idToken) });
    if (!response.ok) throw new Error("Failed to load messaging bindings"); return response.json();
}
export async function save_messaging_binding(payload: any, idToken: string) {
    const response = await fetch("/save_messaging_binding", { method: "POST", headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" }, body: JSON.stringify(payload) });
    const result = await response.json().catch(() => ({})); if (!response.ok) throw new Error(result.error || "Save binding failed"); return result;
}
export async function delete_messaging_binding(binding_id: string, idToken: string) {
    const response = await fetch("/delete_messaging_binding", { method: "POST", headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" }, body: JSON.stringify({ binding_id }) });
    const result = await response.json().catch(() => ({})); if (!response.ok) throw new Error(result.error || "Delete binding failed"); return result;
}
async function documentProcessingRequest(path: string, idToken: string, body?: unknown) {
    const response = await fetch(path, { method: body ? "POST" : "GET", headers: { ...(await getHeaders(idToken)), ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
    const result = await response.json().catch(() => ({})); if (!response.ok) throw new Error(result.error || "Document processing request failed"); return result;
}
export const get_document_processing_providers = (token: string) => documentProcessingRequest("/document_processing/providers", token);
export const save_document_processing_provider = (payload: any, token: string) => documentProcessingRequest("/document_processing/providers/save", token, payload);
export const test_document_processing_provider = (provider_id: string, token: string) => documentProcessingRequest("/document_processing/providers/test", token, { provider_id });
export const delete_document_processing_provider = (provider_id: string, token: string) => documentProcessingRequest("/document_processing/providers/delete", token, { provider_id });
export const get_document_processing_profiles = (token: string) => documentProcessingRequest("/document_processing/profiles", token);
export const save_document_processing_profile = (payload: any, token: string) => documentProcessingRequest("/document_processing/profiles/save", token, payload);
export const delete_document_processing_profile = (profile_id: string, token: string) => documentProcessingRequest("/document_processing/profiles/delete", token, { profile_id });
export const get_document_processing_routing_rules = (token: string) => documentProcessingRequest("/document_processing/routing-rules", token);
export const save_document_processing_routing_rule = (payload: any, token: string) => documentProcessingRequest("/document_processing/routing-rules/save", token, payload);
export const delete_document_processing_routing_rule = (rule_id: string, token: string) => documentProcessingRequest("/document_processing/routing-rules/delete", token, { rule_id });
export const explain_document_processing_route = (payload: any, token: string) => documentProcessingRequest("/document_processing/explain-route", token, payload);
export const get_document_processing_upload_options = (token: string) => documentProcessingRequest("/document_processing/upload-options", token);

async function audioRequest(path: string, idToken: string, body?: unknown) {
    const response = await fetch(path, {
        method: body ? "POST" : "GET",
        headers: { ...(await getHeaders(idToken)), ...(body ? { "Content-Type": "application/json" } : {}) },
        body: body ? JSON.stringify(body) : undefined
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Audio request failed");
    return result;
}
export const get_audio_profiles = (token: string) => audioRequest("/audio/profiles", token);
export const get_audio_options = (token: string, agentId?: string) => audioRequest(`/audio/options${agentId ? `?agent_id=${encodeURIComponent(agentId)}` : ""}`, token);
export const get_audio_routing = (token: string) => audioRequest("/audio/routing", token);
export const save_audio_routing = (mode: string, token: string) => audioRequest("/audio/routing/save", token, { mode });
export const save_audio_profile = (payload: unknown, token: string) => audioRequest("/audio/profiles/save", token, payload);
export const delete_audio_profile = (profile_id: string, token: string) => audioRequest("/audio/profiles/delete", token, { profile_id });
export async function test_audio_profile(file: File, profileId: string, idToken: string): Promise<{ message: string; model: string; latency_ms: number; measured_seconds: number; billed_seconds: number; duration_source: string; text: string }> {
    const form = new FormData();
    form.append("file", file);
    form.append("profile_id", profileId);
    const response = await fetch("/audio/profiles/test-transcription", { method: "POST", headers: await getHeaders(idToken), body: form });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Audio Profile test failed");
    return result;
}
export async function transcribeAudioApi(
    file: File,
    profileId: string,
    idToken: string,
    agentId: string | undefined,
    conversationId?: string,
    scope: "chat" | "playground" = "chat"
): Promise<{ text?: string; attachment?: PreparedAudioInput }> {
    const form = new FormData();
    form.append("file", file);
    form.append("profile_id", profileId);
    if (agentId) form.append("agent_id", agentId);
    if (conversationId) {
        form.append("conversation_id", conversationId);
        form.append("scope", scope);
    }
    const response = await fetch("/audio/transcriptions", { method: "POST", headers: await getHeaders(idToken), body: form });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Audio transcription failed");
    return result;
}
export async function listAudioAttachmentsApi(conversationId: string, idToken: string): Promise<PreparedAudioInput[]> {
    const response = await fetch(`/audio/attachments?conversation_id=${encodeURIComponent(conversationId)}`, {
        headers: await getHeaders(idToken)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Unable to load conversation audio");
    return result.attachments ?? [];
}
export async function deleteAudioAttachmentApi(attachmentId: string, conversationId: string, idToken: string): Promise<void> {
    const response = await fetch(`/audio/attachments/${encodeURIComponent(attachmentId)}`, {
        method: "DELETE",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: conversationId })
    });
    if (!response.ok && response.status !== 404) {
        const result = await response.json().catch(() => ({}));
        throw new Error(result.error || "Unable to remove conversation audio");
    }
}
export async function deleteConversationAudioApi(conversationId: string, idToken: string): Promise<void> {
    const response = await fetch("/audio/attachments", {
        method: "DELETE",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: conversationId })
    });
    if (!response.ok) {
        const result = await response.json().catch(() => ({}));
        throw new Error(result.error || "Unable to clear conversation audio");
    }
}
export async function synthesizeAudioApi(text: string, profileId: string, idToken: string, agentId?: string): Promise<Blob> {
    const response = await fetch("/audio/speech", {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify({ text, profile_id: profileId, agent_id: agentId, response_format: "mp3" })
    });
    if (!response.ok) {
        const result = await response.json().catch(() => ({}));
        throw new Error(result.error || "Speech generation failed");
    }
    return response.blob();
}

// ─── Chart Capability Binding ────────────────────────────────────────────────
// ⭐ CHART CAPABILITY: CRUD สำหรับผูก "ความสามารถสร้างกราฟ" เข้ากับ agent
//    ใช้ pattern เดียวกับ mail binding (GET /chart_bindings + POST insert/delete/toggle)
import { ChartBindingData } from "./models";

async function chartBindingError(response: Response, operation: string): Promise<Error> {
    let detail = "";
    try {
        const body = await response.json();
        detail = typeof body?.error === "string" ? body.error : typeof body?.message === "string" ? body.message : "";
    } catch {
        // The status text is still useful if a proxy returned a non-JSON body.
    }
    return new Error(detail || `${operation} failed (${response.status} ${response.statusText})`);
}

export async function get_chart_bindings_by_agent(agent_id: string, idToken: string): Promise<ChartBindingData[]> {
    const response = await fetch(`/chart_bindings?agent_id=${agent_id}`, {
        method: "GET",
        headers: await getHeaders(idToken)
    });
    if (!response.ok) throw await chartBindingError(response, "Get chart bindings");
    return response.json();
}

export async function insert_chart_binding(payload: Omit<ChartBindingData, "_id">, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/insert_chart_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    if (!response.ok) throw await chartBindingError(response, "Add chart capability");
    return response.json();
}

export async function delete_chart_binding_by_id(binding_id: string, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/delete_chart_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ binding_id })
    });
    if (!response.ok) throw await chartBindingError(response, "Delete chart capability");
    return response.json();
}

export async function toggle_chart_binding_by_id(binding_id: string, enabled: boolean, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/toggle_chart_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ binding_id, enabled })
    });
    if (!response.ok) throw await chartBindingError(response, "Toggle chart capability");
    return response.json();
}

export async function update_chart_binding(payload: ChartBindingData, idToken: string): Promise<SimpleAPIResponse> {
    const headers = await getHeaders(idToken);
    const response = await fetch("/update_chart_binding", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({
            binding_id: payload._id,
            chart_selection_mode: payload.chart_selection_mode ?? "auto",
            auto_generate: payload.auto_generate ?? false,
            color_palette: payload.color_palette,
            title_template: payload.title_template,
            trigger_keywords: payload.trigger_keywords,
            enabled: payload.enabled,
            default_chart_type: payload.default_chart_type,
            allowed_chart_types: payload.allowed_chart_types
        })
    });
    if (!response.ok) throw await chartBindingError(response, "Update chart capability");
    return response.json();
}

export async function getAgentInvocationKeys(teamId: string, idToken: string): Promise<AgentInvocationKeyOptions> {
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/agent-api-keys`, { headers: await getHeaders(idToken) });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Unable to load Agent API keys");
    return result;
}

export async function createAgentInvocationKey(
    teamId: string,
    payload: AgentInvocationKeyCreatePayload,
    idToken: string
): Promise<AgentInvocationKeyCreatedResponse> {
    const response = await fetch(`/teams/${encodeURIComponent(teamId)}/agent-api-keys`, {
        method: "POST",
        headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
        body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Unable to create Agent API key");
    return result;
}

export async function rotateAgentInvocationKey(
    teamId: string,
    keyId: string,
    expiryDays: number,
    idToken: string
): Promise<AgentInvocationKeyCreatedResponse> {
    const response = await fetch(
        `/teams/${encodeURIComponent(teamId)}/agent-api-keys/${encodeURIComponent(keyId)}/rotate`,
        {
            method: "POST",
            headers: { ...(await getHeaders(idToken)), "Content-Type": "application/json" },
            body: JSON.stringify({ expiry_days: expiryDays })
        }
    );
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Unable to rotate Agent API key");
    return result;
}

export async function archiveAgentInvocationKey(
    teamId: string,
    keyId: string,
    idToken: string
): Promise<void> {
    const response = await fetch(
        `/teams/${encodeURIComponent(teamId)}/agent-api-keys/${encodeURIComponent(keyId)}/archive`,
        { method: "POST", headers: await getHeaders(idToken) }
    );
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Unable to remove Agent API key");
}

export async function revokeAgentInvocationKey(
    teamId: string,
    keyId: string,
    idToken: string
): Promise<void> {
    const response = await fetch(
        `/teams/${encodeURIComponent(teamId)}/agent-api-keys/${encodeURIComponent(keyId)}`,
        { method: "DELETE", headers: await getHeaders(idToken) }
    );
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Unable to revoke Agent API key");
}
