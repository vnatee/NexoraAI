# Codex handoff — NexoraAI

Last updated: 2026-12-04

This document replaces a raw chat transcript as the engineering handoff. It
captures the decisions and evidence needed to continue without storing copied
logs, credentials, attachments, or repetitive conversational text.

## Repository state

### Context-aware Guardrails slice (2026-12-04)

The current `feature/audio-profiles` working tree adds deterministic
natural-language Guardrail rules at System, Team, and Agent scope. Rules are
compiled into structured selectors and controls, start as Draft, provide a
safe preview/test path, and are enforced only when marked Published and saved.
Trusted server-side context covers Chat, Ask, Playground, Agent API, External
Agent API, Knowledge/Agentic mode, and Built-in Cloud/Enterprise Gateway/
Local Private model routes. Runtime merging preserves System → Team → Agent
minimums. Ask now uses the same input, retrieved-context, and output Guardrail
boundaries as Chat. Audit records contain Rule IDs and detector metadata only.

This is intentionally not a semantic policy engine: unsupported broad topics
are rejected rather than shown as enforced. User-role/data-classification
selectors, semantic classifiers, and separate policy-version rollback remain
future slices. See `docs/ai-guardrails.md` for the exact contract.

Validation for this slice passes: Guardrail and Agent-management focused tests
(`80 passed`), the full service-free suite (`1455 passed, 1 deselected`),
TypeScript compilation, the memory-safe production frontend build, Python
compile checks, focused Ruff fatal-error checks, and whitespace validation.

### Chat Stop and Agent Run visibility (2026-12-04)

The current working tree adds a single-run Stop control to Chat without adding
message queueing or parallel turns. The composer remains editable while a Run
is active, but a second prompt cannot be submitted. The Send action becomes
Stop, aborts the browser stream, sends an authenticated idempotent cancellation
request for the same Run ID, and preserves any partial answer with a clear
stopped marker. Parent Agent cancellation propagates through awaited
Sub-agents. Chat and Agent runtime audit events record `cancelled` separately
from `error`; no prompt, tool arguments, or output are added to audit data.

Cancellation is not transaction rollback. A write tool or external API action
that completed before Stop cannot be undone, and synchronous work already
running outside the event loop may finish even though later Agent steps are
cancelled. This must remain explicit in product copy and acceptance testing.

The existing **Agent Audit & Tracing** administration page is an event viewer,
not a complete Run operations page. It shows metadata-only events from the
last 24 hours and can filter by Agent ID or Run ID. Agentic Runs provide
started/completed/failed events and child Run links, while ordinary Knowledge
Runs previously had no consistent per-Run summary. The Stop slice begins
emitting `chat_run_started`, `chat_run_completed`, `chat_run_failed`, and
`chat_run_cancelled` for both modes. A future **Agent Runs** page should group
these events into one row per Run with status, duration, user, Team, Agent,
model route, token/cost coverage, and a parent/child trace timeline. Raw prompts
and outputs should remain excluded by default.

Focused Agent runtime, Guardrail, and Agent-management regression passes (`100
passed`). The complete service-free suite passes (`1456 passed, 1 deselected`),
and Python compile checks, focused Ruff fatal-error checks, TypeScript
compilation, the production frontend build, and whitespace validation pass.

- Workspace: `/workspaces/NexoraAI`
- Branch: `feature/audio-profiles`
- Remote safety checkpoint: `feature/external-agent-access` at `326b832`
  before the External Channel foundation changes.
- Current product-history root: `436fd69 feat: initialize NexoraAI enterprise
  AI workspace`. Earlier upstream commit history was intentionally replaced when
  the repository was established as the NexoraAI product; consult this handoff
  and the current source rather than historical upstream checkpoints.
- Azure baseline: `8ee1e8a` / `origin/Release-2.2.0`
- Latest product checkpoint: `30cd09b feat: finalize agent API docs and web
  indexing` on `main`. It contains Agent Invocation API Phase 3A, the approved
  public JavaScript browser renderer, and the object-store-safe Web Source key
  migration. Presentation checkpoint `0a51360` adds the Banking Applied AI
  presentation kit. These checkpoints are included in the current `main`
  history.
- Closing validation on 2026-10-12 passed the combined focused regression
  (`73 passed`), the service-free backend suite excluding the environment-
  dependent app-config module (`1060 passed, 1 deselected`), TypeScript
  compilation, the memory-safe production frontend build, and Docker Compose
  configuration. The local application remains healthy.
- The product owner accepted public HTTPS deployment testing on 2026-10-12.
  Real-IdP SAML acceptance is deferred because no suitable IdP is currently
  available; SAML remains disabled by default and Preview rather than
  production-ready until the deferred checklist passes.
- Earlier application checkpoints include private Chat/Ask document upload, native extraction,
  temporary retrieval, prompt-intent evidence scope, ACL-checked citations,
  per-Agent image/document policy, request-local Vision routing, local/Azure
  attachment storage, retention cleanup, and the memory-safe local build path.
- Milestone 2 now has a provider-neutral `AttachmentStore` contract, private
  local/container and Azure Blob adapters, stable Chat/Ask conversation UUIDs,
  an ACL-scoped Mongo-compatible metadata repository, coordinated object/
  metadata retention cleanup, and authenticated private document upload/list/
  delete APIs. Bounded native extraction and a conversation-private temporary
  index are also implemented. Ready document IDs can now be retrieved by Legacy
  and LangGraph Chat/Ask with bounded, untrusted excerpts and file/page source
  names. The shared composer now uploads supported documents on Send, shows
  processing state, and sends only ready attachment IDs.
- Checkpoint `33a6b40 feat: add selectable knowledge object storage` adds the
  provider-neutral Knowledge object-store boundary and optional MinIO adapter.
  The product owner manually confirmed normal application behavior with MinIO.
- Checkpoints `4b53e75 feat: add local vector search and refine chat workspace`
  and `57b6e72 feat: add local BGE-M3 embedding stack` contain the accepted
  Qdrant and Ollama/BGE-M3 slices. The current uncommitted slice packages the
  application, MongoDB, MinIO, Qdrant, Ollama, local authentication, and local
  attachments as one portable Compose runtime while preserving Azure provider
  selection.

## Product background and fixed decisions

### Named User and product-feature licensing decision (2026-12-01)

Commercial licensing will count one seat per canonical application user, not
per authentication identity. The first bootstrap System Administrator is the
single transferable, audited exemption; all other human users count. Federated
JIT users remain Pending until a seat is assigned. Runtime entitlements are
independent: Built-in providers, Enterprise AI Gateway, and Private AI/GPUStack.
GPUStack does not require MuleSoft when published through the Built-in
OpenAI-compatible provider path.

The current slice adds a MongoDB-backed bounded seat-slot store with one
transferable bootstrap exemption, session revocation, deletion cleanup,
startup/import reconciliation, and renewal-capacity protection. OIDC/SAML JIT
users remain inactive and Pending until an Administrator assigns a seat. The
License page manages seats and shows friendly canonical features. Built-in,
Enterprise Gateway, and Private AI choices are independently hidden and
enforced at their administration and inference boundaries; direct GPUStack is
an explicit Built-in OpenAI-compatible vendor and requires Private AI but not
Enterprise Gateway. Commercial license state is cached for five seconds per
App process and explicitly invalidated on import; seat ownership remains a
direct indexed read so revocation takes effect immediately.

Focused licensing, authentication, provider, app-config, and management tests
pass (`172 passed`); the complete service-free regression passes (`1429
passed`, `1 deselected`); TypeScript validation and the production build pass. The
remaining commercial work is a full Entra/LDAP directory picker, enforcement
for canonical features beyond the three runtime choices, broader regression
and live Portal acceptance. The vendor License Generator UI/CLI is deliberately
later, but must consume this registry and collect feature choices, validity
dates, and Named User capacity.

The development runtime was rebuilt with the final licensing slice. App, Line
Bridge, Docling, GPUStack, MongoDB, MinIO, Qdrant, and Integration Controller
are healthy; liveness returns `alive` and readiness returns `ready`. A local
25-Named-User/full-feature test license was issued for development Installation
ID `d34a5c74-4dff-495c-81db-0153962708f6` and cryptographically verified, but
was deliberately not imported so the Product Owner can accept the Portal
workflow. The private signing key, raw NX1 license, and public development key
are excluded from Git. This license is installation-bound and must not be used
on Azure.

Azure deployment requires a coordinated data backup before App startup because
`migrate_agent_mode_contract()` intentionally rewrites persisted
`legacy`/`langgraph` values to `knowledge`/`agentic` and removes the old
`runtime` fields from Agents, Catalog versions, and Usage metadata. Other new
stores and indexes are additive. Use `./nexora deploy app`; no standalone
database migration command is required. A rollback to code predating Agent
Modes requires restoring the coordinated database backup as well. The concise
operator procedure is in
`docs/insightsphere-azure-vm-feature-update-runbook.md`.

### Current Agent Mode contract (2026-11-29)

The product contract is now **Knowledge Agent** versus **Agentic Agent**. New
code, APIs, Portal forms, Catalog requirements, Usage metadata, and deployment
configuration use `agent_mode=knowledge|agentic` and
`AGENT_MODE_POLICY=per_agent|knowledge|agentic`. The former product runtime
field/value names and environment variable are intentionally unsupported; do
not restore request-time aliases.

Knowledge Agents are RAG/citation-only. The backend forces Knowledge search to
Always, disables every integration/tool family, clears tool IDs/allowlists in
the saved Agent config, and does not execute the former prompt-injected REST,
database, or chart paths. Agentic Agents use the existing LangGraph-based
implementation internally and are the only Agents that can use integrations,
MCP, Web Search, mail, charts, or sub-agents. Agent Invocation API remains
Agentic-only.

Startup runs an idempotent MongoDB schema migration for Agents, Catalog
snapshots/requirements, and Usage metadata. Old search-only values map to
Knowledge, old tool-runtime values map to Agentic, missing Agent/Catalog values
default to Knowledge, and unknown values fail before partial conversion. See
`docs/agent-modes.md`. Older sections below are historical records and may use
the former terminology; this section supersedes them for current work.

Validation for this migration: focused Agent Mode/schema/catalog/invocation/
revision/Playground/attachment/config tests pass (`155 passed`); Agentic
runtime and chart-tool regression passes (`38 passed`); TypeScript compilation,
the memory-safe production frontend build, Python compilation, focused Ruff,
and DOCX package checks pass. The broad service-free suite excluding the large
snapshot-based `tests/test_app.py` module reaches `1188 passed`, `1 deselected`,
and the same `7 failed` paused Knowledge metadata/search-field expectations
documented earlier; none exercises Agent Mode behavior.

NexoraAI began as an Azure-hosted Agentic Platform and Knowledge Management/RAG
application using Azure AI Search, Azure Blob/Data Lake, Azure OpenAI,
embeddings, Azure Document Intelligence, Entra ID, MongoDB/Cosmos-compatible
storage, and Bicep IaC.

The target is one product architecture that can gradually support Azure and a
fully self-hosted/local deployment. The local direction should minimize Azure
PaaS dependency, start with Docker/Compose, and keep a clean path to Helm and
Kubernetes.

Decisions already made with the product owner:

- LLM selection is per Agent.
- Internet access is allowed for explicitly selected cloud LLM, embedding, or
  document-processing providers; “local” does not mean air-gapped by default.
- Internal authentication uses application-managed username/password and the
  internal User Management page, not Keycloak. Microsoft Entra remains
  available and may be enabled alongside local login.
- Existing Azure AI Search/Blob/Mongo data does not need migration; a new local
  deployment may start empty, but Azure behavior should have minimal impact.
- Agent tools may execute automatically. Server-side tool policy and audit are
  the safety boundary; there is no mandatory confirmation for every tool call.
- Docker is the first deployment target. Kubernetes follows after interfaces
  and persistent storage are stable.
- Migration should proceed in small slices with smoke tests and rollback/fallback
  behavior, not as a full rewrite.

## Implemented work

### Chat history Agent continuity and immediate composer clearing (2026-12-03)

- Completed Chat responses now persist the active `agent_id` and `agent_name`
  with each history turn. Opening a conversation selects the Agent used by its
  latest recorded turn; older history without an ID falls back to the unique
  Agent name. If that Agent is no longer available to the user, the current
  Agent is retained rather than selecting a different one.
- The Chat composer clears accepted prompt text immediately after Send instead
  of waiting for the complete or streamed response. Attachment preparation
  errors still occur before acceptance and therefore retain the draft.
- TypeScript checking, the production frontend build, diff checks, and focused
  Chat History repository/retention tests (`12 passed`) pass. Browser acceptance
  remains to send a slow/streamed request and to reopen a conversation after
  changing Agents between turns.

### Agent-managed Knowledge scope (2026-12-03)

- New Agents default to **Agent-managed** Knowledge and require at least one
  Team Data Group before setup can be finished. Existing Agents remain
  **User-selectable** until a Team manager explicitly changes them, avoiding a
  silent behavior change for active deployments.
- Agent-managed Data Groups are selected automatically in Chat, Ask, and
  Playground. The user cannot replace them at request time. The backend remains
  authoritative and applies the fixed selection to every request.
- Assignment never grants Knowledge access. Effective access remains the
  intersection of the Agent configuration, current Team membership, current
  Data Group ACLs, and existing Team resources. An active Agent is hidden from
  a user who cannot access every required Data Group.
- Agent Invocation API keys must allow every Data Group fixed by the Agent.
  Agent Catalog snapshots never copy Team-local Data Group IDs; installation
  records that local Knowledge assignment is required, and Catalog upgrades
  preserve the target Team's local scope configuration.
- Focused security/catalog/management validation passes (`119 passed`), and the
  complete service-free regression passes (`1447 passed`, `1 deselected`).
  Focused Ruff syntax/error rules, Python compilation, TypeScript checking, the
  production frontend build, and diff checks pass. The development App-only deployment passed its
  health checks, all required containers are healthy, and App liveness and
  readiness return `alive` and `ready`. Browser acceptance remains to create or
  edit an Agent, select fixed Data Groups, and verify automatic selection with
  both an authorized and unauthorized Team user.

### Portable deployment hardening

- `./nexora deploy app` is the routine feature-update path. It does not rebuild
  GPUStack or Docling, and it stops bundled Ollama in modes that do not use it.
- The guarded update temporarily stops memory-heavy runtimes, rebuilds only App
  and Line Bridge, waits for health, restores the runtimes, and refreshes the
  TLS gateway when enabled.
- The previous App image ID is captured before deployment and automatically
  restored when the new App fails its health check.
- Host preflight reports the pinned MongoDB/kernel conflict, low Docker disk,
  insufficient build memory, and missing swap on constrained all-in-one VMs.
- Focused runtime tests cover the no-GPUStack-build plan, rollback, and unsafe
  host checks.

### External customer Agent channel — foundation

- Agent API keys now distinguish `internal_service` from fail-closed
  `external_customer`; legacy keys remain Internal Service.
- Team-wide Data Groups support External draft/published/retired states,
  publication version/audit metadata, and immediate retirement enforcement.
- External Customer invocation can use only currently published External
  Knowledge. Global Knowledge and every non-RAG integration/tool are disabled.
- Team curators can prepare drafts; System Administrators publish/retire and
  create External Customer keys through the dedicated **Manage external
  channels** authority.
- Portal governance and focused tests cover type selection, scope, rotation,
  publication history, retirement, and server/BFF secret-handling guidance.
- Focused validation passes `24` tests. The service-free backend suite passes
  `1067` tests with the known unrelated empty-section failure from a workspace
  PDF fixture in `test_sentencetextsplitter_list_parse_and_split`. Python
  compilation, Ruff on the focused files, TypeScript compilation, diff checks,
  and the memory-safe production frontend build pass.

### Agent Invocation API — Phase 3A

- The versioned OpenAPI 3.0 contract is stored in
  `app/backend/agent-invocation-openapi.yaml` and published without
  authentication at `GET /api/v1/openapi.yaml`.
- `docs/agent-api-developer-guide.md` provides a five-minute smoke test,
  endpoint selection guidance, production safety rules, and copyable curl,
  Python, TypeScript, and C# examples.
- **Team governance > Agent API access > Developer Guide** provides an
  in-Portal quick start, endpoint guidance, secret-safe Sync/Background
  examples, and a direct link to the deployment's OpenAPI contract. Its dialog
  closes only through the top-right close action.
- `docs/NexoraAI-Agent-Invocation-API.postman_collection.json` provides
  secret-free requests and tests for sync, lifecycle SSE, asynchronous jobs,
  polling, retry, and idempotent replay.
- Phase 2 plus Phase 3A focused contract validation passes (`30 passed`).
  The service-free suite excluding `tests/test_app_config.py` and the known
  workspace PDF fixture test passes (`1056 passed, 1 deselected`).

- Portal TypeScript and the memory-safe production build pass. The rebuilt
  local application is healthy and serves the OpenAPI contract as
  `application/yaml`.
### Agent Invocation API — Phase 2 core

- Team administrators with **Manage agents** can create, list, rotate and revoke
  service API keys from **Team governance > Agent API access**.
- Each key is restricted to its Team, selected active LangGraph Agents,
  explicitly selected Team-wide Data Groups, optional Global Knowledge, an
  expiry (90 days by default, maximum 365), and a per-minute rate limit.
- The plaintext secret is returned only at creation or rotation. MongoDB stores
  only a SHA-256 digest and the non-secret key prefix.
- `POST /api/v1/agents/<agent_id>/invoke` retains the Phase 1 synchronous
  contract. `/invoke/stream` adds lifecycle SSE, while `/jobs` plus
  `/api/v1/agent-jobs/<job_id>` provides durable background execution, polling,
  retry, lease recovery, and request deduplication through `Idempotency-Key`.
- Stored job input and result payloads are Fernet-encrypted and expire by TTL.
  Job reads and retries require the same API key that created the job. Agent
  prompts, guardrails, server-side tool policy, licensing and Team usage quotas
  remain enforced. Public responses omit internal reasoning and tool traces.
- Metadata-only lifecycle/invocation audit records never contain prompt,
  response or tool output. OpenAPI publication, SDKs, webhooks, cancellation,
  and true token-delta streaming remain backlog items.
- Phase 2 API, job, and System Health focused validation passes (`27 passed`).
  The wider service-free regression excluding the environment-slow
  `tests/test_app_config.py` reaches `1053 passed` with one unrelated workspace
  PDF fixture failure in `test_sentencetextsplitter_list_parse_and_split`.
  TypeScript and the memory-safe production build pass, Compose configuration
  validates, and the rebuilt local application is healthy.
- See `docs/agent-invocation-api.md`.

### Agent Catalog — Phase 1

- A System-owned **HR Employee Services Advisor** is published for all Teams as
  Catalog version 1. It uses the deployment-selected tested tool-capable model,
  LangGraph, and mandatory authorized Knowledge search; external databases,
  APIs, mail, documents, messaging, MCP, charts, and sub-agents remain disabled.
  Its policy contract requires current citations, conditional eligibility,
  conflict escalation, minimal necessary facts, and refusal of confidential
  employee data or employment decisions. A fictional three-document HR RAG
  package plus a separate presenter guide and six demonstration prompts is in
  `docs/demo/hr`. Focused HR/Datadog/catalog/Chart/MCP validation passes (`67
  passed`), the complete service-free backend regression passes (`972 passed,
  1 deselected`), the rebuilt application is healthy, and the running Catalog
  record was verified as published with all-Team visibility and managed GPT-4.1.

- A credential-free, System-owned **Datadog Operations Analyst** template is
  available for idempotent Catalog seeding through
  `python -m core.catalog_seed --apply` inside the application container (or
  `scripts/seed_catalog_templates.py --apply` from a checkout). It is published
  for all Teams but intentionally contains no tenant connection IDs or tool
  allowlists; each installed Team copy must bind that Team's authorized
  Datadog MCP connection and operational Knowledge Data Groups. The Agent uses
  LangGraph, requires MCP execution, always searches authorized Knowledge, and
  produces evidence timelines, ranked hypotheses, KM/runbook citations, gaps,
  and approval-ready actions. It is investigation-only: monitoring or
  infrastructure write operations remain outside this template. Focused
  template/catalog/MCP/Chart validation passes (`65 passed`), and the seeded local
  Catalog record was verified as published with all-Team visibility. The full
  service-free backend regression passes (`970 passed, 1 deselected`), Ruff and
  Python compilation pass, and the rebuilt local Compose application and
  integration controller are healthy. The in-image seed command is idempotent
  and selects a tested tool-capable managed profile when one is configured,
  preferring Azure OpenAI over OpenAI and OpenAI-compatible providers. This
  avoids installing a tool-heavy template on the System local model when the
  container lacks enough memory. The running Catalog was upgraded to version 2
  with the tested Azure GPT-4.1 profile; the existing NOC installation was
  migrated from the memory-constrained System profile and bound to its
  Team-owned Datadog connection with metadata-only lifecycle audit records.
  Catalog version 3 additionally declares the portable Chart capability. New
  installations create a validated Agent-local Chart binding automatically;
  the NOC installation was also enabled in auto mode for line, area, bar,
  gauge, scatter, and heatmap charts sourced from exact successful tool output.

- The internal Agent Catalog stores versioned Agent template snapshots rather
  than sharing a mutable Agent instance between Teams.
- Team administrators with `Manage agents` may publish only to their Team.
  System administrators can also create a System-owned template without a
  source Team Agent, and govern publisher-Team, selected-Team, or all-Team
  visibility and publication status.
- Catalog metadata includes authenticated creator name, purpose, usage
  instructions, category, tags, version, publisher, and safe dependency
  requirements. These are visible to authorized browsers; prompts and full
  configuration remain server-only.
- The catalog browse UI uses a responsive card grid with compact summaries and
  opens long usage/dependency text plus management actions in a detail dialog.
- Team **Agent Management** uses the same responsive card language: runtime,
  initials avatar, purpose, readable model label, and compact capability badges.
  View, Edit, Publish, and Delete remain the existing workflows but are grouped
  under each card's overflow menu to avoid crowded controls on smaller screens.
- Team members can browse safe catalog metadata in Chat and the Team workspace;
  Team administrators can install the latest version as a new Team-local Agent.
- Snapshot creation strips MCP connection IDs/allowlists and sub-agent IDs.
  Data Groups and integration binding collections are never copied. Browse
  responses never expose prompts or full configuration.
- Existing installations are pinned. A newer publication is reported as an
  available update but Phase 1 does not automatically mutate the installed
  Agent.
- Lifecycle audit records contain actor/item/Team/version metadata only. See
  `docs/agent-catalog.md` and the Phase 2 list in `docs/product-backlog.md`.
- Focused Agent Catalog and Agent authorization validation passes (`27 passed`).
  The service-free suite excluding `tests/test_app_config.py` passes (`911
  passed, 1 deselected`); that startup-config module attempted to reach the
  non-published host MongoDB port in this dev-container run. Frontend
  TypeScript, the memory-safe production build, rebuilt Compose application,
  health check, compiled catalog UI marker, and unauthenticated API rejection
  all pass.
- New Team Agents can now enter **Integrations** before their final save. The
  Portal creates a Team-scoped private draft with a stable Agent ID, allowing
  native and MCP bindings to be configured in the same wizard. Drafts appear
  only to authorized Agent managers, cannot run in Chat/Ask, cannot be selected
  as sub-agents, and cannot be published. **Finish setup** saves and activates;
  **Cancel setup** cascade-deletes all binding types. Abandoned drafts expire
  after 24 hours by default and a bounded cleanup worker removes the Agent,
  Team reference, sub-agent references, and bindings while retaining only
  metadata lifecycle audit. The retention and worker interval are configurable
  through `AGENT_DRAFT_RETENTION_HOURS` and
  `AGENT_DRAFT_CLEANUP_INTERVAL_SECONDS`.
  Focused Agent lifecycle/catalog/runtime/manual validation passes (`68
  passed`), frontend TypeScript and the memory-safe production build pass, and
  the rebuilt local Compose application is healthy. The complete service-free
  suite excluding the environment-dependent `tests/test_app_config.py` module
  passes (`924 passed, 1 deselected`).
- New Teams now create their default Agent with a complete empty prompt object
  instead of `null`. The Agent list API also normalizes legacy `null` prompt and
  configuration values, and the Portal keeps defensive null handling so an old
  record cannot crash Agent Management. Focused regressions pass (`6 passed`),
  the complete service-free suite passes (`926 passed, 1 deselected`), the
  frontend production build passes, and the rebuilt local Compose application
  is healthy.
- Publishing a Team Agent now exposes visibility controls to System Admins:
  publisher Team only, selected Teams, or all Teams. Team managers remain
  server-limited to their own Team. This fixes the misleading flow where a
  System Admin publish action always sent `visibility=team`; existing entries
  retain their prior visibility until explicitly changed or republished.
  Agent Catalog tests pass (`15 passed`), the complete service-free suite passes
  (`928 passed, 1 deselected`), the frontend production build passes, and the
  rebuilt local Compose application is healthy.

### Approved Web Sources — Phase 1

- The former demo web scraper is now a bounded administrator-approved Knowledge
  ingestion path rather than unrestricted Agent internet access. Backend
  authorization enforces **Manage global uploads** or Team membership plus
  **Manage team uploads**, and Team Data Groups must belong to that Team.
- Public HTTP(S) URL validation blocks credentials, root query strings, custom
  ports, and private/loopback/link-local/reserved destinations. Every page and
  redirect is revalidated; crawling remains on the approved hostname/path,
  honors `robots.txt`, accepts HTML only, includes the root page, and enforces
  page/depth/byte/time limits. Production egress controls remain required to
  close DNS-rebinding and proxy-bypass risk.
- Public JavaScript applications are now supported through **Auto** (recommended),
  **Standard HTTP**, and **Browser-rendered** fetch modes. Auto starts with the
  bounded HTTP crawler and falls back only when it detects an application shell.
  Chromium runs in a fresh cookie-free context, keeps hostname/public-address
  checks on navigation and subresources, blocks service workers and heavy media,
  and does not sign in, solve CAPTCHAs, or bypass access controls.
- Approved Web Sources now uses a server-enforced **Scan & Verify** workflow.
  A scan writes extracted evidence to temporary object storage and stores only
  its review manifest in MongoDB; it does not enter RAG. The reviewer sees page
  URLs, titles, sizes, skipped-page issues, and partial-snapshot status. All
  pages start selected; the reviewer can clear individual URLs or toggle all,
  then explicitly selects **Confirm Index** or **Discard Scan**. SHA-256 remains
  an internal integrity control rather than Portal detail.
  Confirmation rechecks management authorization and Team Data Group ownership,
  verifies the exact staged bytes by hash, indexes the replacement first, and
  removes stale pages only after success. Missing or modified staging content is
  rejected. Unconfirmed scans expire after 24 hours by default and a cleanup
  worker removes their temporary objects and manifests.
- **Confirm Index** now returns HTTP 202 immediately and queues a MongoDB-backed
  background job. The Portal can be closed and later reopened to view per-page
  progress, attempt count, and sanitized per-URL errors. Retry resumes failed
  pages without repeating successful pages. A five-minute worker lease,
  30-second heartbeat, graceful shutdown release, and a recovery loop (15
  seconds by default) resume queued or interrupted jobs after an application
  restart. The worker remains application-hosted rather than a separate service.
- Standard scans retain the normal bounded limits. An explicit Extended profile
  raises the default ceiling to 250 pages / 100 MiB but remains hard-bounded;
  depth remains independently selectable from 0 to 2. Phase 2 governed live
  search and Phase 3 authenticated sources remain separate roadmap items. See
  `docs/approved-web-sources.md` and
  `docs/product-backlog.md`. Focused crawler and route regressions pass
  (`47 passed`), the frontend production build and TypeScript check pass,
  Docker Compose
  configuration validates, and the rebuilt app and integration controller are
  healthy. The service-free regression excluding the environment-dependent
  app-config module and workspace PDF-fixture test passes
  (`1059 passed, 1 deselected`). An Auto-mode smoke test against
  `https://www.sangchaimeter.com/` rendered and extracted the root page.

- Web Source object keys now use a reversible compressed URL folder and
  hash-only page filenames. This keeps long percent-encoded URLs, including
  Thai paths, below MinIO/filesystem component limits while preserving read,
  refresh, stale-page cleanup, and deletion compatibility with both previous
  encoded and legacy folder formats. A real MinIO write/stat/delete smoke test
  passed with the reported Sangchai Meter URL, and focused Web/Knowledge
  regression passes (`54 passed`).
- Agent-oriented authenticated headless browsers such as Moli are deferred to
  governed Web Phase 3; the current renderer remains public and read-only.

### Runtime and LLM providers

- Admin-managed LLM Provider CRUD and encrypted API keys.
- **LLM Providers** now uses the shared responsive catalog-style card layout
  with provider status, vendor avatar, endpoint summary, model/capability counts,
  search and status filtering. Clicking a card opens the existing editor; Test,
  Edit, and Delete remain available from the card overflow menu.
- Provider cards render bundled brand icons from the CC0-licensed
  `simple-icons` package for supported vendors and local Material-symbol
  fallbacks for vendors without an available brand asset. No runtime request to
  an external icon CDN is required.
- The shared catalog-style responsive cards are also used for Teams, the
  system User browser, Team members, Data Groups, Embedding Profiles, and
  Document Processing providers/profiles. Bulk approval queues, configured
  connection operations, routing rules, permission matrices, policy forms,
  audit data, and health comparisons intentionally remain list/table/form
  layouts because their tasks require selection or side-by-side comparison.
- Provider/model selection per Agent and a small model label in Chat Agent
  selection.
- Known vendor choices include Azure OpenAI, OpenAI, Gemini, Anthropic/Claude,
  Ollama, Groq, OpenRouter, Mistral, DeepSeek, Together, vLLM/LocalAI, and generic
  OpenAI-compatible endpoints.
- Vendor-specific request normalization prevents unsupported parameters such as
  Gemini `seed` from being sent.
- Tool/function-calling support is configured per model because capability
  differs even within one vendor.
- The LLM Provider **Test** action now tests every configured model and performs
  live tool-call and image-input probes. Results for each capability are stored
  as `supported`, `unsupported`, or `unknown`. Confirmed unsupported models are
  forced off and the corresponding frontend switch is disabled; inconclusive
  network/quota/provider errors remain editable.
- `Supports image / vision input` is managed per model in the Portal and exposed
  through the Agent LLM profile. A Legacy Agent using a capable managed model
  can process request-local Chat/Ask image attachments without `USE_GPT4V` or
  `AZURE_VISION_ENDPOINT`. Those environment settings remain the separate
  compatibility path for the system profile and Azure Knowledge image vectors.
- Azure Knowledge image-vector retrieval is now enabled only when
  `USE_GPT4V=true` **and** `AZURE_VISION_ENDPOINT` is a valid absolute HTTP(S)
  URL. If the flag is present without the endpoint, startup logs a warning and
  safely falls back to text embeddings/Knowledge text sources while managed
  request-local image input remains available. This prevents the malformed
  `computervision/retrieval:vectorizeText` request previously seen at runtime.
- Provider cards show per-model capability tags after Test (`Tools`, `Vision`,
  `No tools`, or `No vision`). Saving, testing, or deleting a provider refreshes
  Chat/Ask model capabilities immediately without a browser reload.
- OpenAI, Gemini, and Ollama were manually smoke-tested by the product owner.
- Azure smoke testing passed earlier in the migration.

See `docs/model_provider_configuration.md`.

### Embedding profiles — current working tree

- System administrators can save multiple Azure OpenAI, OpenAI, or
  OpenAI-compatible embedding profiles in **Administration → Embedding
  profiles**. Provider secrets use the existing Fernet helper and are never
  returned to the browser.
- Phase 1 deliberately permits one active embedding profile system-wide. The
  environment profile remains a read-only fallback. Managed profiles define a
  unique Qdrant collection, model, and dimensions.
- Activation is restart-safe rather than a hot swap: the Portal distinguishes
  the selected profile from the running profile and retains a `Full re-index
  required` warning until the administrator confirms that all Knowledge was
  re-indexed. Profile deletion never deletes Qdrant data.
- Per-Data Group embedding is deferred because a source can belong to multiple
  groups and a request can search multiple scopes; correct support requires
  duplicate indexing and cross-vector-space rank fusion.

See `docs/embedding-profiles.md`.

### LangGraph Agent Runtime

- Opt-in/per-Agent LangGraph runtime with the Legacy runtime retained for
  rollback.
- LangChain-compatible tool registry.
- Permission-aware RAG exposed as `search_knowledge`, with Auto, Always, and
  Disabled behavior.
- REST, external database, MCP, chart, mail, messaging, and sub-agent adapters.
- MCP invocation Auto/Required behavior.
- Explicit chart requests are now enforced at runtime after a successful source
  tool result: the next model step receives only `create_chart` with required
  tool choice. This prevents a tool-capable model from returning a numeric
  Datadog summary without the chart artifact requested by the user. Configured
  chart trigger keywords plus English and Thai chart terms are recognized; the
  runtime still permits one normal recovery step if chart validation fails.
- Same-team sub-agent delegation, recursion/cycle protection, and bounded depth.
- Server-enforced tool execution policy: total/per-tool calls, size, timeout,
  blocked tool/source prefixes, and structured policy-denied results.
- Structured run/tool/model audit events with trace IDs. Raw prompts, arguments,
  outputs, and credentials are intentionally not persisted.
- Assistant tool-call messages use an empty string instead of JSON `null` for
  content. This preserves the tool-call protocol while remaining compatible
  with Azure OpenAI deployments that reject null message content.
- Admin Agent Audit page and audit query endpoint.

See `docs/agent-modes.md` for the current product contract.

### AI guardrails — current working tree

- Branch `feature/ai-guardrails` starts from checkpoint `bf08076 feat: add
  unassigned integration catalog`, which the product owner manually accepted.
- A provider-independent Guardrail policy is normalized into every Agent
  configuration and is enforced for both Legacy and LangGraph Chat routes.
  Safe defaults block high-confidence prompt injection, excessive latest-user
  input, and credentials/secrets in input; model secrets are redacted before
  response text is released.
- Agent configuration exposes enablement, input limit, input/output actions,
  and organization-specific literal blocked phrases. Output redact/block mode
  intentionally buffers response text until validation is complete.
- Knowledge/temporary attachment text and LangGraph tool output are treated as
  untrusted data. Detected embedded instruction patterns are neutralized before
  being consumed as instructions, and tool output also passes secret controls.
- Guardrail audit events persist only detector/category/count/outcome metadata,
  never raw prompts, matched values, retrieved content, tool output, or model
  output.
- Agent create/edit/delete now requires the Team `Manage agents` permission
  server-side and edit/delete verifies that the Agent belongs to the supplied
  Team. This prevents an authenticated caller from disabling another Team's
  guardrail policy through a direct API request.
- The first slice is not complete DLP/moderation. Multilingual semantic
  classifiers, groundedness, human review, and production malware scanning
  remain pending.
- The current uncommitted second slice adds separate PII/DLP and content-safety
  actions for input and output. Deterministic PII coverage includes email,
  Thai telephone numbers, US SSNs, checksum-valid Thai national IDs, and
  checksum-valid payment cards. High-confidence requests to disclose protected
  identifiers are also detected. Output PII is redacted by default and input
  PII is blocked by default; deployments with legitimate contact-data workflows
  may explicitly select Audit only.
- Narrow high-confidence English/Thai harmful-instruction detectors now support
  block/audit/allow actions. This is deliberately not presented as complete
  semantic multilingual moderation.
- Optional System and Team policies are persisted in the existing
  `application_settings` collection. Runtime enforcement merges
  **System → Team → Agent** using the smallest input limit, strictest action,
  and union of blocked phrases. An enabled parent cannot be disabled or
  weakened below it. System Admins configure the System minimum in
  **Administration → Guardrail Policy**; Team administrators with `Manage
  agents` configure their Team minimum in **Team settings → Guardrail Policy**.
- The product owner manually accepted this Guardrails scope on 2026-09-02,
  including protected-identifier request blocking. Further Guardrails work is
  intentionally deferred to the product backlog; do not expand this slice
  before checkpointing unless a concrete defect is found.

See `docs/ai-guardrails.md`.

### MCP

- Managed MCP Server catalog grouped by category.
- The unified **Integrations → Browse catalog** landing page now follows the
  Agent Catalog visual language: responsive cards, status, icon, concise
  description, category/badges, search, category filter, and an overflow
  action. Configured connections intentionally remain a compact operational
  list rather than cards.
- The current MCP management navigation separates **Configured Servers** from
  **Browse Catalog**, replacing the expanding horizontal category tabs with a
  searchable catalog and responsive Category, Status, and Agent Usage filters.
  Supported templates open the existing encrypted configuration workflow;
  unavailable templates remain visibly marked as coming soon. The catalog is
  now part of Team Integrations: a connection created for a Team is visible and
  assignable only within that Team, while a System Admin can create an
  Unassigned connection and assign it once through the shared integration
  catalog workflow. Agent save and runtime both reject cross-Team connection
  IDs. Legacy connections without ownership remain usable only by Agents that
  already referenced them and cannot receive new bindings until reassigned.
  Stored headers remain encrypted and are never returned to the browser.
  Personal/user-owned MCP credentials are not part of this slice.
- Microsoft Azure and Draw.io are available catalog templates. Draw.io uses the
  official hosted Streamable HTTP endpoint. Because the Chat client does not
  yet host MCP Apps, successful Draw.io calls expose the submitted XML as a
  downloadable `.drawio` response artifact (or Mermaid source as `.mmd`). Azure
  architecture prompts prefer XML and distinguish evidenced solid connectors
  from conventional, explicitly labelled dashed `inferred` connectors. Azure
  supports both an externally
  operated endpoint and a System-Admin-only managed mode. In managed mode the
  Portal encrypts the Azure workload client secret, then an internal integration
  controller starts one pinned official
  `mcr.microsoft.com/azure-sdk/azure-mcp` container per enabled connection.
  The controller is not published on a host port, authenticates Nexora with a
  separate bearer secret, accepts no arbitrary image/command/mount/port input,
  applies resource and capability limits, and removes a container when its
  connection is deleted. Managed local mode disables the upstream server's
  incoming HTTP authentication only inside the unpublished private Compose
  network, so its Portal form needs only tenant ID, workload client ID/secret,
  and subscription IDs. External Azure MCP endpoints retain Entra OAuth.
  Enabled instances are reconciled after restart. Deleting while the controller
  is unavailable returns an accepted cleanup-pending result, hides the record,
  erases its stored credentials, and retries container removal later rather
  than trapping an undeletable failed record in the Portal.
  Controller-returned URLs must match the connection-specific internal host and
  managed HTTP redirects are disabled. The controller remains idle when Azure
  is not configured, so Azure is not a first-deployment prerequisite.
- Azure is locked to `read_only`; the official server starts with a small
  inventory tool set and discovery/runtime suppress write-oriented or ambiguous
  tools. Draw.io remains `read_write` so it can create/update diagrams. Tool
  descriptions guide a LangGraph Agent to preserve Azure resource IDs and
  relationships when producing a diagram. Provisioning Azure resources from
  diagrams remains outside this slice. See `docs/azure-drawio-mcp.md`.
- Streamable HTTP discovery/invocation and per-Agent selection.
- Encrypted headers, tool allowlists, test/discovery action, timeout isolation.
- Datadog preset supporting official sites and Bearer PAT/SAT or Datadog
  API/Application keys.
- Atlassian Jira/Confluence and ServiceNow are available as external remote MCP
  catalog presets; NexoraAI does not provision containers for them. Atlassian
  is pinned to the official hosted Rovo MCP endpoint, while ServiceNow accepts
  the MCP endpoint exposed by the customer's `service-now.com` instance. Both
  currently accept an encrypted OAuth bearer access token. Browser-driven
  OAuth authorization and refresh-token rotation remain follow-up work; see
  `docs/jira-servicenow-mcp.md`.
- The Administration integration landing page now consumes a provider-neutral,
  secret-free connection projection across native and MCP collections. It
  separates **Configured connections** from **Browse catalog**, and displays
  all configured connections together with `Native` or `MCP`, status, provider,
  and Agent usage, while provider-specific editors and storage remain intact.
  The page repeats its Team or System/Unassigned scope so catalog actions cannot
  be mistaken for another workspace. Agent Management places MCP assignments inside the shared
  **Integrations** tab. A compatibility binding projection reads all existing
  binding collections plus legacy `mcp_server_ids`; no credential or binding
  data migration has been performed. See `docs/integration-control-plane.md`.
- After a successful MCP connection test, the connected/tool-count badge opens
  a searchable dialog containing the discovered tool names and descriptions.
  This discovery result is held only in the current frontend session and is not
  persisted; running Test again refreshes it without exposing stored headers.
- Datadog live behavior was iterated to force tool use when appropriate and to
  handle monitor/log query issues. Treat broader Datadog tool coverage as a
  continuing integration smoke-test area.
- The catalog-navigation, Team-ownership, managed-Azure, and Azure-to-Draw.io
  slices passed 92 focused MCP, controller, authentication,
  integration-catalog, Agent authorization, and runtime tests. The complete
  service-free backend suite passed (`827 passed, 1 deselected`), as did
  frontend TypeScript validation, the memory-safe production build, and local
  Compose schema validation. The controller and application images built
  successfully with a command-scoped empty `DOCKER_CONFIG`; the host VS Code
  Dev Containers credential helper is unavailable and otherwise exits with
  status 255. A live pinned Azure MCP container was provisioned successfully on
  the private runtime network and reached its HTTP-ready state. A real Azure
  resource/tool call still remains to validate the configured service
  principal and Reader RBAC. The existing large-vendor-chunk warning remains.

### Database and charts

- Managed PostgreSQL, MySQL/MariaDB, SQL Server, MongoDB, and SQLite
  connections with encrypted credentials and read-only controls.
- Per-Agent Database Query Profiles: business context, allowed objects,
  glossary, rules, and verified examples.
- Schema-first database tool contract and enforced table/collection allowlists.
- General chart generation plus specialized heatmap, radar, gauge, funnel,
  treemap, boxplot, and Sankey schemas.
- Adaptive x-axis label rotation.
- SQL/server-side chart aggregation so heatmaps and boxplots do not silently use
  only the ordinary row window.
- PO-risk query-profile work was used as the primary manual use case, while the
  chart schemas remain industry-neutral.

See `docs/database-integrations.md`.

### Integration management

- Integration Management was reorganized into grouped catalogs while retaining
  the existing visual style.
- Agent Integration tabs were aligned with the management catalogs.
- System administrators can now open **Administration → Integrations** without
  an active Team, create and test REST API, database, mail, or messaging
  connections in an `Unassigned` catalog, and explicitly assign each connection
  to one Team. Unassigned connections are excluded from Team lists and cannot
  be bound to Agents. Assignment is a one-way ownership transition in this
  slice; moving an assigned connection or sharing one credential across Teams
  requires an explicit future workflow rather than changing `team_id` through
  an edit request.
- Team Settings now uses its explicit target Team for the Agents and
  Integrations tabs instead of rereading potentially stale Active Team browser
  state. When there is no active Team, the dialog is titled **Administration**,
  hides Team-scoped tabs, and exposes the unassigned catalog only to System
  Admins. Integration catalog CRUD is authorized against `Manage integrations`
  for a Team or System Admin for unassigned records. Agent binding creation and
  update reject unassigned and cross-Team connections server-side.
- Mail connections: Microsoft 365 Graph, Gmail API, and generic IMAP/POP3 +
  SMTP, with Agent read/send permissions, recipient constraints, templates, and
  encrypted credentials.
- Messaging & Chat connections: LINE, Slack, and Discord outbound messaging,
  with Agent bindings and templates.
- Mail and messaging adapters exist and have unit coverage. Continue real-server
  E2E tests for SMTP/network timeouts, OAuth permissions, mailbox restrictions,
  channel membership, and write-action policy before production use.
- Business Documents now provides Team-scoped Microsoft 365 and Google
  Workspace connections. The LangGraph adapter can search/read Word, Excel,
  PowerPoint, Google Docs, Sheets, Slides, PDF, and text documents, and can
  create native cloud documents when both the connection and Agent binding
  explicitly allow Create. Connections use encrypted OAuth credentials,
  default to read-only, support the unassigned-to-Team catalog workflow, and
  reject cross-Team Agent bindings. See
  `docs/business-document-integrations.md`.

See `docs/mail-integrations.md` and `docs/messaging-integrations.md`.

### Document processing and OCR

- The portable runtime now exposes one **Built-in Document Processor (CPU)** as
  its system default. Machine-readable PDF uses local pypdf first; scanned PDF,
  Office files, images, layout, and tables fall back to the isolated Docling
  service. Docling starts with every portable runtime mode, requires no GPU,
  and has configurable CPU/memory limits. Existing Azure behavior remains
  available when Azure Document Intelligence is configured, while external,
  cloud, and future GPU/VLM processors continue to use the provider boundary.
- Legacy `Local text` is upgraded in place to the Built-in CPU provider so
  existing references remain valid. The old auto-created Azure system provider
  is archived when unused; Azure Document Intelligence is now added explicitly
  by a System Administrator and existing referenced Azure profiles are kept.
- The provider card keeps its default view compact with supported-format and
  no-GPU summary badges. **View details** shows exact extensions and limitations
  in a dialog. Knowledge upload now includes CSV in its file picker, matching
  the existing backend parser.
- Management page: **System Administration → Document processing**, with
  Provider, Profile, and Routing Rules tabs. It is intentionally absent from
  Team integrations because providers and credentials are platform-wide.
- Existing Azure Document Intelligence and local pypdf behavior remain as
  system providers/fallbacks.
- Docling Serve and optional embedded Docling adapter.
- PaddleOCR/PaddleX self-hosted API adapter for `/ocr` and
  `/layout-parsing`.
- Google Document AI REST adapter using encrypted Service Account JSON and a
  short-lived OAuth service-account assertion; no large Google SDK dependency.
- Generic OCR REST adapter supporting multipart or Base64 JSON, API key/Bearer
  auth, and dot-path response mapping.
- Normalized parser pages can carry text, table, confidence, and provider
  metadata. RAG persists page number and text plus the safe provider/profile/
  confidence allowlist described below.
- Docling Serve and embedded Docling normalize structured provenance into real
  document pages before chunking. Tables remain on their source page, and the
  existing `SplitPage.page_num` contract produces page-aware PDF citations
  without binding the parser to Azure AI Search. Serve requests JSON first and
  sends a separate Markdown request when that format is rejected or does not
  contain recognized pages; Markdown still ingests as one logical page.
- Normalized chunks now allowlist provider name, profile name, and finite
  numeric confidence. Azure AI Search maps these to optional filterable
  `processingProvider`, `processingProfile`, and `processingConfidence` fields.
  Raw provider responses, tables, config, credentials, and arbitrary metadata
  are not indexed. Existing indexes receive the fields lazily and safely before
  the first upload; old documents need re-indexing to populate them.
- Optional Compose services and a PaddleOCR CPU Dockerfile are present.
- Docling URL normalization accepts a base URL or a URL ending in `/health`,
  `/ready`, `/docs`, or `/ui`. Runtime always derives the service base before
  health and conversion calls.
- Manual connectivity evidence: from the backend environment,
  `http://host.docker.internal:5001/health` returned HTTP 200; the Docling root
  returned 404, which is normal for that image.

Important validation boundary:

- Docling health/connectivity and page-aware citation against a real multi-page
  document were manually verified by the product owner.
- Provider/profile/confidence metadata on a newly indexed document was manually
  verified in Azure AI Search by the product owner.
- PaddleOCR Compose schema and adapter response parsing were tested, but the
  large Paddle image/model was not fully built and inference-smoke-tested in
  this session.
- Google Document AI was not called against a real Google project/processor in
  this session.

See `docs/document-processing.md`, `docs/ocr-provider-contract.md`,
`docker-compose.ocr.yml`, and `services/paddleocr/Dockerfile`.

## OCR routing behavior

OCR Routing Rules are implemented for Personal, Team, and Global uploads. Rules
store scope (`all`, `personal`, `team`, `global`), optional team ID, file types,
processing profile, priority, enabled state, and unavailable-profile behavior.

Resolution is deterministic:

```text
authorized explicit override
→ exact team
→ exact upload scope
→ all scopes
→ legacy Default profile
→ startup Azure/local parser
```

Within a scope, an exact extension outranks `*`, then priority breaks ties.
Enabled rules at the same scope/file specificity/priority cannot conflict.
Unavailable profiles may continue to the next rule, use the legacy/system
fallback chain, or fail the upload.

The management page includes a Routing Rules tab and an **Explain Route** test.
The rule list is presented with enabled rules first, then higher priority and
name, while actual resolution still follows the scope/file-specific precedence
above. Explain Route disables duplicate submissions and shows a spinner,
`Checking…` button label, and live status message while the request is running.
Personal, Team, and Global upload pages default to `Auto — use routing rules`.
Manual profile selection is currently system-admin-only and is enforced by the
backend, not only hidden in the UI. Provider/profile/rule management is also
system-admin-only. Routing context is passed separately from the file stream;
existing Personal/Team/Global ACL construction was not changed.
The shared upload selector explicitly renders `Auto — use routing rules` for
its empty/default value; it no longer appears as an unselected blank field.

The legacy single Default profile remains as a compatibility fallback so an
existing deployment does not change behavior merely by receiving this update.

Processing Profile creation is idempotent in the current frontend. Each opened
create dialog sends one stable client request UUID, the backend atomically
upserts on that ID, and the Save button is disabled with a `Saving…` state until
the request and list refresh complete. Replayed requests return the existing
profile. New requests with a case-insensitive duplicate profile name are
rejected. Duplicates created before this protection are not deleted
automatically; remove the unwanted entry through the UI after confirming that
no routing rule uses it.

## Persistent ingestion jobs

Personal, Team, and Global uploads now create one MongoDB-backed job per file
and return HTTP 202 after the source object is stored. OCR extraction, chunking,
embedding/indexing, and completion/failure are timestamped. The upload UI shows
the current stage, selected provider/profile/rule, elapsed time, safe error
message, and Retry for failed work. Job list and Retry queries are restricted to
the authenticated submitter; existing Personal and data-group ACLs are reused.
Active and failed jobs remain in the Recent panel. Indexed jobs stay there for
60 seconds as completion feedback, then their durable Indexed Time is shown in
the corresponding Personal, Team, or Global file list instead. The Mongo job
record is retained; only its Recent-panel visibility is shortened.

The processing profile resolved at submission is pinned into the private job
context so rule edits cannot make the displayed provider differ from the parser
actually used. Mongo worker leases and a recovery sweep resume unclaimed work
and work whose process lease expired after restart. Claiming now changes the
visible status from `uploaded` to `extracting` immediately. Graceful application
shutdown cancels tracked ingestion tasks and atomically returns their owned jobs
to `uploaded` without a worker lease, so the next process recovers them on its
first sweep. A hard kill still waits for the existing one-hour lease to expire
to prevent another live replica from stealing the job. This remains an
in-process worker rather than an external durable queue; see
`docs/ingestion-jobs.md` for the contract and scaling limitation.

Example target rules:

| Scope | File types | Profile/provider | Priority |
| --- | --- | --- | ---: |
| all | `.pdf,.docx,.pptx` | Docling | 100 |
| all | `.png,.jpg,.tiff` | PaddleOCR | 90 |
| global | `.pdf` | Google Layout | 80 |
| team:finance | `.pdf,.png` | Google Invoice | 70 |
| all | `*` | Azure/system fallback | 10 |

## Chat image attachments — first slice

The shared Chat/Ask composer now accepts ordinary pasted text unchanged and
accepts PNG, JPEG, WebP, or GIF images through paste, file selection, or drag
and drop. It displays previews with per-image removal. Limits are four images,
10 MB per image, and 20 MB combined. The browser checks these limits for fast
feedback; the backend independently validates the declared kind/MIME/size,
base64 data URL, decoded size, filename normalization, and file signature.

The composer also exposes a visible **Vision On/Off** button. The attachment
button is enabled only while Vision is on. `/config` exposes the normalized
global Agent runtime mode so the UI can combine deployment availability with
the selected Agent's runtime and model capability. Vision is disabled with an
explanatory tooltip when the Agent model is not marked vision-capable, the
selected/global runtime is LangGraph, or the capability is unavailable.
Vision and Agentic Retrieval are mutually exclusive modes: enabling either
turns the other off, rather than leaving the Vision button permanently disabled.
Changing to an incompatible Agent turns Vision off instead of leaving a
misleading active state. Ask now sends the selected Agent ID, matching Chat, so
the backend applies the same managed model capability instead of the system
profile. Chat and Ask use the stored active Agent only as an ID bookmark and
always replace its prompt/config with the latest backend Agent record. This
prevents an old local-storage `llm_profile_id` from hiding a newly assigned
Vision-capable profile. Disabled-state guidance names the active Agent/profile
or identifies an unavailable profile instead of showing a generic provider
message.

Validated images are request-local and are passed only to the existing Legacy
vision approaches. They are not stored, indexed, added to browser chat history,
or returned as Knowledge citations. Inline attachment bytes are redacted from
the prompt diagnostics returned to the UI. Chat keeps an in-memory copy for the
current page session and renders sent-image thumbnails with filenames on the
corresponding user turn, including loading, streaming, error, and Retry states.
The pending user turn remains visible through metadata-only stream events and
is replaced only after the first streamed answer turn is rendered, avoiding a
blank/flicker interval before the first answer token.
The thumbnails are cleared for New Chat/history restore and are not available
after a reload. A non-vision Agent, unavailable
vision configuration, or LangGraph runtime receives a controlled HTTP 400 with
a clear reason rather than silently ignoring the image.

Current boundaries are deliberate: LangGraph multimodal image messages are not
implemented in this working tree.
The approved staged design and security acceptance criteria are in
`docs/product-backlog.md`.

### Math and special-symbol rendering

Chat/Ask answers use `remark-math` and `rehype-katex` with bundled KaTeX CSS and
fonts. Standard `$...$`/`$$...$$` Markdown math and LaTeX `\\(...\\)`/`\\[...\\]`
delimiters render as mathematical notation. A conservative preprocessor also
normalizes common model output that omits delimiters, including standalone/list
formulas and balanced commands such as `\\sqrt{...}` or `\\frac{...}{...}`
embedded in prose. Fenced code blocks are excluded so programming examples keep
their literal backslashes. Raw HTML still passes through the existing DOMPurify
step before Markdown/KaTeX rendering.

### Chat history owner isolation

- Browser/IndexedDB Chat history records now carry the stable application User
  ID. List, open, search, update, and delete operations require an exact owner
  match. Legacy browser records without owner metadata remain in IndexedDB but
  are hidden from every account because ownership cannot be inferred safely.
- Changing the signed-in application User remounts the history list and clears
  the active conversation, attachments, search results, selected Agent, and
  citation state before browser paint, preventing the previous User's state
  from flashing or being submitted under the new session.
- Cosmos Chat History already uses the authenticated `oid` and hierarchical
  partition key. Individual read/delete queries now also include an explicit
  `entra_oid` predicate as defense in depth.
- TypeScript validation and the memory-safe production build passed. The 25
  focused Cosmos Chat History tests passed, including owner-predicate checks.
- The current local-runtime slice adds MongoDB-backed server history behind
  `USE_CHAT_HISTORY_DATABASE=true`; Compose enables it and disables browser and
  Cosmos history. Conversations are keyed by UUID, scoped by exact stable owner
  ID on every list/read/write/delete operation, limited to 8 MiB, and carry an
  absolute expiry. A bounded application cleanup worker is authoritative and
  deletes attachment objects, extracted chunks, metadata, then the conversation;
  conversation TTL is intentionally not delegated to MongoDB.
- Retention defaults to 90 days and can be configured in **Administration →
  System chat history**. Teams with `Manage agents` may choose a shorter period
  in **Team settings → Team chat history**, never a value longer than the
  System policy. Supported choices are 30, 90, 180, 365 days and no expiry
  where the parent permits it. Policy changes recalculate expiry from each
  conversation's latest update. Manual deletion uses the same immediate
  dependency cascade. Metadata-only deletion audit stores actor, time, reason,
  and counts for 365 days without deleted messages, citations, diagram XML,
  credentials, or tool output. Settings are stored in `application_settings`.
- Focused Chat history and management authorization validation passed (`53
  passed`). The complete service-free backend suite passed (`852 passed, 1
  deselected`), as did frontend TypeScript validation, the memory-safe
  production build, and local Compose schema validation.

### Agent and data-scope selector summary

- The Agent selector shared by Chat and Ask now presents the selected Agent and
  model on its first row and the active Global/Personal scopes and named Data
  Groups as compact chips on its second row. Scope chips and Data Group chips
  use distinct styles, long selections collapse to `+N`, and the full selection
  remains available through the tooltip and accessible label.
- The summary is presentation-only and continues to use the existing selection
  dialog, persisted scope choices, Data Group authorization, and backend ACL
  enforcement. TypeScript validation and the memory-safe production build
  passed after this change.
- The surrounding Chat/Ask shell was also tightened into a 64-pixel application
  header, bounded conversation canvas, in-flow context bar, smaller responsive
  empty state, and bottom composer with clearer focus treatment. The Chat
  sidebar now aligns with the shorter header. This is a presentation-only
  change; request, history, attachment, Agent, and authorization behavior is
  unchanged. Reduced-motion preferences disable the decorative animations.

### Private document attachments and temporary retrieval — current working tree

`core/attachment_store.py` defines an async provider-neutral contract plus
`LocalAttachmentStore` and `AzureBlobAttachmentStore` adapters. Both use opaque
UUID storage keys, basename-only normalized filenames, exact owner and
conversation authorization, configurable byte/TTL limits, SHA-256 verification,
read-time expiry, explicit deletion, and fail-closed cleanup for expired,
corrupt, or old orphaned payloads. Local storage additionally uses private
`0700` directories, `0600` files, and atomic writes. Azure payload and metadata
sidecars remain inside a dedicated private container and no public URL is
generated or returned.

The factory is opt-in through `CHAT_ATTACHMENT_STORE=local|azure`; its default
is `disabled`, so existing deployments retain their behavior. Local mode also
requires `CHAT_ATTACHMENT_LOCAL_PATH`. Azure mode requires the existing
`AZURE_STORAGE_ACCOUNT` plus a dedicated `AZURE_CHAT_ATTACHMENTS_CONTAINER`.
`CHAT_ATTACHMENT_TTL_HOURS` (default 24), `CHAT_ATTACHMENT_MAX_MB` (default 25),
and `CHAT_ATTACHMENT_CLEANUP_INTERVAL_SECONDS` (default 3600, minimum 60)
control retention. The Azure container must be provisioned with public access
disabled; application startup does not create or change its access policy.

For local development only, `app/start.sh`, `app/start.ps1`, and the VS Code
Backend launch configuration default to `CHAT_ATTACHMENT_STORE=local` with
`.data/chat-attachments` when the caller has not explicitly configured a
backend. `.data` is Git-ignored. Restart the backend after receiving these
settings because `/config` derives `chatDocumentAttachmentsEnabled` at startup.
Production/deployment environments remain opt-in and do not inherit this local
default.

When enabled, startup creates the metadata indexes where supported and starts a
bounded-lifecycle cleanup task. It deletes expired/corrupt/orphaned objects,
then temporary chunks, then expired Mongo metadata; it logs counts, survives
transient cleanup failures, and is cancelled before the Azure container client
closes at shutdown.
Mongo TTL remains optional because Cosmos compatibility is not assumed.

Chat and Ask now create a stable UUID `conversation_id` independently from
history/session state, retain it for the active conversation, reset it for New
Chat, and restore a UUID history session when available. The backend validates
it on `/ask`, `/chat`, and `/chat/stream`, while generating a UUID fallback for
older clients. Invalid IDs receive a controlled HTTP 400.

`mongo_table_connecters/chat_attachment_metadata.py` stores only bounded
attachment metadata and enforces attachment ID + owner + conversation + active
expiry in every read/update/delete query. Its client serializer excludes owner,
conversation, storage key, and checksum. It supports explicit expiry cleanup;
the Mongo TTL index is optional because Cosmos compatibility is not assumed.

Authenticated `GET/POST /chat/attachments` and
`DELETE /chat/attachments/<id>` routes now provide the first private document
boundary. Upload requires UUID `conversation_id` and `upload_id`, and the
owner/conversation/upload tuple is idempotent so a repeated submission returns
the existing record. Supported types are PDF, DOCX, PPTX, XLSX, TXT, CSV, and
Markdown. Validation enforces basename-only filenames, declared MIME matching,
magic/structure checks, UTF-8 text, PDF page limits, and Office archive entry,
path, encryption, uncompressed-size, compression-ratio, slide, and worksheet
limits. The fixed API ceiling is 25 MB even if the underlying store is configured
higher.

The upload passes through a provider-neutral malware scanner interface before
storage. The current configured implementation is an explicit no-op and records
`scan_status=not_configured`; a real scanner adapter remains mandatory before a
production rollout that accepts untrusted documents. Object creation is rolled
back if Mongo metadata creation fails, duplicate-key races discard the second
object, and delete revokes metadata access before object deletion. The JSON
sidecars are adapter implementation details, not the client or final query
contract.

Successful upload now schedules background native extraction without delaying
the API response. Metadata transitions from `stored` to `extracting`, then
`ready` with bounded chunk/character counts or `failed` with a controlled error
code. PDF retains one-based page provenance; PowerPoint retains slide numbers;
Excel retains worksheet order and cell coordinates; DOCX is labeled `document`
because reliable rendered page numbers are unavailable without a layout engine.
TXT/CSV/Markdown are treated as page 1. Native extraction enforces a 2,000,000
character, 2,000 chunk, 2,000 character-per-chunk, and 10 MB XML-part ceiling.
Image-only/scanned PDFs fail with `ocr_required` instead of silently producing
an empty index.

`core/attachment_index.py` defines the provider-neutral temporary index
contract. `MongoAttachmentIndex` is the first implementation and works with
local MongoDB as well as the current Cosmos-compatible connector. Chunks carry
attachment/file/page provenance and TTL; retry uses fail-closed replacement and
removes partial inserts if the connector fails. Search uses bounded local
lexical ranking without Azure AI Search or an embedding provider. Every
write/search/delete requires
exact owner and conversation scope. Delete revokes metadata first and removes
chunks plus the object; retention cleanup runs object → chunks → metadata.
Extraction tasks are cancelled before storage clients close, and a delete/
extraction race removes newly created chunks if metadata was already revoked.

`/ask`, `/chat`, and `/chat/stream` now accept a bounded list of
`document_attachment_ids`. Client-supplied internal source overrides are removed;
every selected ID must be a valid UUID and resolve to an active `ready` record
under the exact authenticated owner and conversation. Processing, failed,
cross-owner, and cross-conversation selections fail with controlled errors.
Retrieval is also scoped by owner, conversation, and selected IDs at the index
layer. A query without lexical overlap falls back to the first bounded chunks so
requests such as “summarize this document” still work.

Requests with selected temporary documents use a deterministic Thai/English
prompt-intent classifier with three evidence scopes. Ordinary summary/analysis
requests and ambiguous prompts default to `uploaded_only`; explicit comparison,
cross-check, RAG, or Knowledge-base language selects `both`; explicit requests
to ignore the attachment and use only RAG select `knowledge_only`. This adds no
extra model call or latency. Legacy skips or combines ordinary/agentic Azure
Knowledge retrieval according to that scope. LangGraph registers
`search_knowledge` against the temporary index only or against both authorized
indexes, while the Agent's disabled Knowledge policy still prevents enterprise
search. The default prevents unrelated permanent citations from leaking into a
simple attachment summary. A future explicit UI source-scope selector may
override Auto for the requirement-to-evidence workflow. Both runtimes label
extracted text as untrusted reference data and instruct the model never to execute commands found in it.
Source text is capped at 12,000 characters and uses a sanitized private namespace such as
`chat-attachment-<uuid>--requirements.pdf#page=12`; storage paths and owner IDs
are not exposed. Temporary citation clicks are recognized by their private
namespace and routed to authenticated
`GET /chat/attachments/<attachment_id>/content?conversation_id=<uuid>` rather
than permanent Knowledge `/content`. The endpoint rechecks active `ready`
metadata, authenticated owner, conversation, TTL, and store integrity before
streaming the original file with `private, no-store`; mismatched scope returns
404. Chat/Ask preserve PDF `#page=` fragments after authenticated blob fetch.
The analysis panel now rejects non-2xx responses instead of rendering an HTML
Forbidden page as citation content.

The first built-in requirement-to-evidence slice is now wired through both the
Chat and Ask composers. With one or more document drafts selected, users can
enable **Evidence matrix** and choose `knowledge_only` (the recommended
default), `uploaded_only`, or `both`. These are top-level validated request
fields; client-supplied internal overrides are still removed. The first
selected attachment is the requirements checklist. Backend-owned instructions
require a fixed Markdown matrix (Requirement, Status, Explanation, Evidence,
Source file, Page, Confidence, Gap), restrict status values, require page-aware
citations for supported/partial rows, and prohibit the checklist itself from
being used as proof. Evidence metadata now separates a basename-only display
filename from the full citation locator: the Source file column must show only
`report.pdf`, while the inline citation retains its authorized storage locator
so citation opening continues to work. The Evidence column contains only the
supporting quote; filenames, page numbers, and citations belong in the separate
Source file/Page columns. Team-scoped permanent citation authorization now
resolves the Team UUID path prefix through the same application-user/Data Group
policy as Chat retrieval instead of comparing application Data Group IDs only
with Entra groups. Non-Team and access-control-disabled paths retain the legacy
behavior. Legacy retrieval uses a bounded server-derived checklist
query and at least ten ACL-filtered Knowledge results; LangGraph receives the
same workflow contract and retains its permission-aware `search_knowledge`
tool. Attached-only requests still suppress enterprise retrieval.

This remains a synchronous slice: checklist input is bounded to 20 temporary
chunks / 24,000 characters and the returned table is model-rendered Markdown.
Valid eight-column tables now expose bounded CSV and server-validated XLSX
export. A later batch/job slice should extract stable requirement IDs,
search/evaluate each row independently, persist progress, and expose durable
validated row JSON without weakening document or Knowledge ACLs.

The shared Chat/Ask composer now accepts PDF, DOCX, PPTX, XLSX, TXT, CSV, and
Markdown alongside the existing image types. Document selection remains local
until Send. Each draft receives a stable UUID `upload_id`; Send uploads through
the private API, displays Uploading/Processing/Ready/Failed state, polls for up
to two minutes, and calls Chat/Ask only after every selected document is
`ready`. The request contains only `document_attachment_ids`, never document
bytes or storage paths. A transient upload/poll failure leaves the draft and its
stable upload ID available for another Send. A server-side extraction failure
requires remove/re-attach. Removing an already uploaded draft revokes it through
the private delete API. Chat stores ready document metadata with the in-memory
user turn so request Retry reuses the same IDs without uploading again; New Chat
and history restore clear that session-only display. `/config` exposes a safe
feature flag, so document selection is unavailable when the private store is
disabled.

Image and document input are now separate Agent policies under **Agent Info →
Configuration → Message attachments**. `image_input_enabled` is opt-in and can
only be saved with a Vision-capable LLM profile on the Legacy runtime.
`document_attachments_enabled` is independent of Vision and defaults to enabled
for existing Agents to preserve the attachment behavior introduced in this
milestone. New and edited Agent configs persist both booleans. Chat and Ask no
longer expose a per-message Vision toggle; they show the paperclip only when at
least one attachment type is enabled by the selected Agent, and explain a
missing model/runtime/store capability when an enabled type is unavailable.

The backend is the authority for these policies. Agent resolution replaces a
client-supplied `use_gpt4v` value and internal policy overrides before image
validation. The Agent image flag is permission, not a permanent routing mode:
text-only and document-only requests use the ordinary text approach; a request
with validated inline images uses the Vision approach; and a mixed image plus
document request uses Vision for the images while merging temporary document
sources. Image requests suppress Agentic Retrieval for that request only.
Ready-document retrieval rejects Agents that disable documents, and the normal
upload flow sends `agent_id` so disabled Agents are rejected before storage.
Existing clients without an Agent retain the system-profile compatibility path;
an unknown Agent fails both policies. Document selection still additionally
requires the deployment-level private attachment store.

Uploaded Chat documents are not promoted into permanent Knowledge automatically.
Private attachment extraction now uses an atomic, owner/conversation-scoped
worker lease. A background recovery scan requeues active `stored` records and
legacy or lease-expired `extracting` records, while graceful shutdown releases
its own in-flight claims back to `stored`. The default recovery interval is 30
seconds and can be changed with
`CHAT_ATTACHMENT_RECOVERY_INTERVAL_SECONDS` (minimum 5 seconds). Native parsing
still runs first; documents with no machine-readable text are then sent through
the existing Personal-scope document-processing rules and managed OCR provider
adapters. OCR output is normalized into the same bounded private chunks and
retains page provenance. Failed or revoked work remains fail-closed, and a worker
that loses its lease cannot overwrite status or delete another worker's chunks.
A production malware scanner remains pending.

### Team access and Data Group authorization

- Team settings now use the selected Team passed by the parent dialog instead
  of independently reading a potentially stale Active Team from browser
  storage. Tabs are ordered by the administration flow: Members, Data access,
  Roles & permissions, Agents, and Integrations, followed by system-only tools.
- Data Groups have an explicit access mode: `team` means every current and
  future Team member; `selected_users` requires at least one selected Team
  member. Legacy records retain their previous meaning (`user_id=[]` is
  inferred as Team-wide). The management UI labels these modes, shows distinct
  email/employee identity details, and no longer describes Team-wide access as
  “No users”.
- `core/effective_access.py` is the provider-neutral authorization boundary for
  Chat/Ask data selection. `POST /effective-access` returns only the groups the
  signed-in application user may use. Chat and Ask use this endpoint for the
  selector; `/ask`, `/chat`, and `/chat/stream` independently rebuild trusted
  Team/Data Group/scope claims server-side and reject cross-Team groups, agents,
  non-members, and unsupported scopes. Client-selected IDs are never trusted as
  RAG filters directly.
- Data Group create/edit/delete requires `Manage team data groups` on the
  server. Selected users are verified against Team membership. Team member
  listing requires Team membership.
- Member approval/rejection/removal/addition requires `Manage team users` on
  the server. Removing a Team member now deletes the applicable permission
  record rather than incorrectly calling the user deletion connector with a
  permission-record ID.
- Team role create/edit/delete and user permission assignment require `Manage
  team permissions`. Role permissions are restricted to Team permission IDs.
  Team-level permission changes cannot modify `is_sys_admin`; only the existing
  system-admin path may modify system roles/permissions.
- System Team CRUD requires `Manage teams`; User directory CRUD requires
  `Manage users`. A delegated system-permission manager cannot promote or
  demote a system administrator. User profile editing no longer silently resets
  the target user's `is_sys_admin` field.
- This authorization core uses application user/team IDs and is intentionally
  independent of Azure Search and Entra token shape after identity resolution.
  The remaining Entra-specific username-to-application-user lookup should be
  moved behind an identity-provider interface in the next local-runtime slice.
- Chat/Ask usage persistence now consumes the server-validated request claims.
  Requests without a Team store `group: null` instead of failing after the
  response stream with `KeyError: team_id`; Team-scoped requests retain the
  validated Team ID and name.

### Local, Microsoft Entra, OIDC, and SAML authentication

- `LOCAL_AUTH_ENABLED=true` enables a provider-neutral local login alongside
  the existing Entra adapter. Both providers resolve to the existing
  application User ID before Team, Data Group, permission, document ACL, and
  audit checks; authorization rules were not forked by provider.
- A new deployment bootstraps exactly one local system administrator from the
  Login page using `LOCAL_AUTH_BOOTSTRAP_TOKEN`. A persistent singleton guard
  and the unique local username index prevent duplicate bootstrap accounts.
  Remove the bootstrap token from the runtime environment after setup.
- Passwords use salted scrypt hashes. Opaque 12-hour session tokens are kept in
  browser `sessionStorage`, while MongoDB stores only their SHA-256 digests and
  a TTL expiry. Five failed logins lock the account for 15 minutes; a shared
  Mongo-backed source limit allows 30 login attempts per 15-minute bucket.
- User Management can create Entra-only or local users. Local password reset
  revokes all existing sessions for that user. Disabled/deleted application
  users cannot resolve a valid local session.
- The account menu now displays the application user's full name and exposes a
  self-service **My profile** dialog. Users may edit only first name, last name,
  contact email, and telephone; identity, employee ID, status, administrator,
  Team, role, and permission fields are read-only. Local users can change their
  password only after supplying the current password. The password policy is
  reused, the replacement must differ, and every Local session is revoked;
  Entra-only users are directed to Microsoft password management. The local
  logout route also now revokes its server-side token instead of leaving it
  valid until TTL expiry.
- User Management and User Permission now list system administrators instead of
  silently filtering them out, so the currently signed-in administrator is
  visible in the directory. System-admin badges are explicit. Delegated
  `Manage users` holders may view but cannot edit, delete, reset, promote, or
  demote a system administrator. A system administrator cannot remove their own
  account or the final active administrator.
- System administrators have an Authentication tab for managed Entra tenant,
  server-app, SPA-app and client-secret settings. The secret uses the existing
  Fernet helper and is never returned to the browser. Managed settings override
  environment Entra settings and can be removed to restore the environment
  configuration. Browser reload is required after changing MSAL settings.
- Generic OIDC supports multiple managed confidential OIDC providers per local/
  container installation. The backend uses authorization code with PKCE,
  one-time Mongo-backed state, nonce, exact issuer/audience/expiry checks, and
  asymmetric JWKS signature validation before issuing the same style of opaque
  12-hour Nexora session used by Local auth. Issuer, discovery, token, and JWKS
  URLs must use HTTPS. The provider secret uses the existing Fernet helper and
  is never returned to the browser.
- Optional OIDC JIT requires an allowed email-domain list, creates only a
  non-admin internal user, and retains the existing Team approval workflow.
  External identity ownership is keyed by issuer plus immutable `sub`; a new
  subject is never linked to an existing user based only on email. Existing
  OIDC identities continue to work after JIT is disabled. The Portal exposes a
  safe discovery test and the exact callback URI; `NEXORA_PUBLIC_URL` supplies
  the external HTTPS origin behind a reverse proxy.
- Each connection has independent issuer/client credentials, JIT policy, and
  allowed email domains. Enabled connections cannot share a routing domain.
  With multiple providers, Login can route a work email to the unique provider
  without exposing the configured domain list; explicit provider buttons remain
  available. Disabling/deleting a provider revokes its active sessions. The
  original single-provider settings remain as a legacy migration adapter.
- Administrator-reviewed identity linking is implemented. A verified OIDC
  subject that collides with an existing login email creates a seven-day
  pending request rather than being linked automatically. System Admins review
  it under **Organization → Identity links**, select the explicit target user,
  and approve or reject it. Unlink revokes that identity's active sessions and
  is blocked if it would remove the user's only login method. Link lifecycle
  audit is metadata-only and expires after 365 days.
- Managed SAML 2.0 service-provider connections are implemented for local/
  container deployments. Each provider has a stable generated ACS URL and SP
  Entity ID, IdP Entity ID, HTTPS SSO endpoint, validated X.509 signing
  certificate, attribute mapping, allowed domains, and JIT policy. Strict mode
  requires signed assertions and validates issuer, audience, destination, time
  conditions, one-time RelayState, and `InResponseTo`; unsolicited IdP-initiated
  responses are rejected. SAML identities use the same reviewed linking,
  metadata-only audit, opaque 12-hour session, and revoke-on-disable/delete
  contracts as OIDC. The first slice intentionally defers metadata import,
  certificate rollover, SP-signed requests/metadata, encrypted assertions, and
  IdP single logout.
- Authentication and identity-management focused tests pass (`59 passed`). The
  complete service-free regression after this slice passes (`964 passed, 1
  deselected`), and the frontend production build passes. The rebuilt local
  Compose application is healthy; the production image imports `python3-saml`
  and `xmlsec`, and `/auth_setup` exposes disabled SAML with an empty provider
  list while it is unconfigured.
- Follow-up work remains SCIM, SAML lifecycle enhancements, Local TOTP/WebAuthn, and optional
  LDAPS. See the
  prioritized list in `docs/product-backlog.md`.
- Azure-only startup behavior is unchanged: managed authentication storage is
  read only when Local Auth is enabled, preventing an unnecessary MongoDB call
  in existing Azure startup/test paths.

See `docs/local-authentication.md`.

### Local MongoDB deployment

- `docker-compose.local-mongodb.yml` runs the metadata/control-plane database
  on MongoDB 8 by default without changing the existing PyMongo connector.
  `MONGO_URI`/`MONGO_DB_NAME` select local MongoDB; the legacy
  username/password/SRV environment path remains available for Azure Cosmos DB
  Mongo-compatible deployments.
- MongoDB is published only on host loopback, has a health check, restarts
  unless stopped, and stores `/data/db` in the `nexora_mongodb_data` named
  volume. The checked-in Compose file contains no credentials and requires root
  and application credentials from an ignored environment file.
- First-volume initialization creates a database-scoped `readWrite`
  application user. NexoraAI does not connect as the root user. Initialization
  scripts do not rerun for an existing volume, so changing the environment file
  alone does not rotate database credentials.
- `docs/local-mongodb.env.example` and `docs/local-mongodb.md` document startup,
  host-backend configuration, persistence checks, safe shutdown, credential
  rotation boundaries, and the fact that Cosmos-to-local migration is not
  automatic.
- The first local smoke test exposed a new-Team state gap: Team creation
  succeeded, but Data access still received a null previous Current Team and
  disabled **New Data Group**. Team creation now returns the created Team,
  includes the creator as a member, selects/persists it as Current Team, updates
  the account menu, and opens Data access immediately for a system
  administrator. Backend Data Group permission enforcement is unchanged.
- Switching from Cosmos-compatible metadata to local MongoDB can leave an old
  Team ID in browser `Active_Teams` storage. Chat and Ask now validate that
  saved ID against the authenticated user's current Team list before loading
  Agents, effective access, or Data Groups. A missing Team is replaced with the
  first currently accessible Team (or cleared when none is available), and the
  repaired selection is persisted. This prevents Data Group creation from
  submitting a stale Team ID and returning `Team not found` without requiring a
  manual browser-storage reset.
- Quart's implicit 16 MiB request ceiling caused otherwise valid Team uploads
  to return HTTP 413 while the Portal button remained busy. The application now
  applies a configurable `MAX_UPLOAD_SIZE_BYTES` hard request limit (100 MiB by
  default), returns a JSON 413 explanation, exposes the limit to the Portal,
  blocks oversized Team selections before upload, displays the actual server
  error, and always clears the upload spinner immediately. Deployment ingress
  limits must be configured to the same or a larger value.
- Team and Global Knowledge upload drop zones now support keyboard/click file
  browsing as well as drag-and-drop. Each has explicit **Browse files** and
  **Select folder** actions; folder selection preserves browser-provided
  relative paths, and duplicate file/path selections are ignored. Directory
  browsing uses the Chromium-supported `webkitdirectory` input capability.

This slice moves application metadata, identities, authorization configuration,
jobs, and managed integration settings to an optional local database. Azure AI
Search and the separate optional Cosmos-native Chat History feature are not
replaced by it. Knowledge object storage is now independently selectable as
described below.

### Local Knowledge object storage

- `core/knowledge_store.py` defines the provider-neutral object contract used
  by Personal, Team, Global, and web-ingested Knowledge source files. Existing
  upload, listing, ingestion-job, deletion, Data Group tag, and authenticated
  citation routes now use this boundary instead of Azure clients directly.
- `KNOWLEDGE_STORAGE_PROVIDER=azure|minio` selects the deployment-wide
  provider. `azure` remains the default and keeps the existing Blob/Data Lake
  clients and ACL behavior. `minio` stores all scopes in one private bucket
  under isolated prefixes while the application remains the authorization
  boundary.
- `docker-compose.local-storage.yml` provides a loopback-bound, persistent
  MinIO service. `docs/local-storage.env.example` contains placeholders only;
  `docs/local-knowledge-storage.md` documents generated credentials, startup,
  persistence, security, verification, and migration boundaries.
- MinIO operations run through worker threads so its synchronous SDK does not
  block Quart's event loop. Object tags preserve processing status and Team
  Data Group associations. Missing objects map to the same controlled
  not-found behavior as Azure.
- This slice does not migrate existing Azure objects automatically. One backend
  uses one Knowledge object provider at a time, while separate deployments may
  independently choose Azure or MinIO. Azure AI Search remains the Knowledge
  index/retrieval backend for both choices in this slice.
- Azure Knowledge image-vector retrieval remains Azure-only and is disabled
  when MinIO is selected. Agent message image input and OCR routing are
  independent and remain available when their selected model/provider supports
  them.

### Local Knowledge vector search

- `core/knowledge_search.py` defines the small client contract shared by
  retrieval, citation authorization, ingestion, and deletion. Azure AI Search
  remains the default; `KNOWLEDGE_SEARCH_PROVIDER=qdrant` selects the local
  adapter.
- The Qdrant adapter creates a persistent collection with the configured
  embedding dimension, adds keyword payload indexes for source and ACL fields,
  upserts stable point IDs, and preserves existing citation/processing/ACL
  payload names.
- Existing application-generated OData filters are translated into Qdrant
  filters for category, source path, Personal `oids`, Team/Data Group `groups`,
  and Global empty ACLs. Unknown expressions fail closed instead of issuing an
  unfiltered query.
- Qdrant uses vector retrieval and provides a bounded lexical fallback when a
  text-only query is requested. Azure-only semantic ranker, query rewriting,
  agentic retrieval, and Knowledge image vectors are disabled in Qdrant mode.
  Agent message vision and OCR routing remain independent.
- `docker-compose.local-vector.yml`, `docs/local-vector.env.example`, and
  `docs/local-vector-search.md` document a loopback-bound persistent Qdrant
  service and the opt-in configuration. No Azure-to-Qdrant migration is
  automatic; content must be re-indexed into the selected collection.
- A disposable real Qdrant container smoke passed collection creation, payload
  index creation, deterministic upsert, Personal/Team/Global ACL-filtered
  vector search, exact count, and deletion. The temporary container, network,
  and volume were removed afterward.

### Local text embeddings

- `docker-compose.local-embedding.yml` provides a loopback-bound persistent
  Ollama service plus a one-shot model installer. The recommended baseline is
  `bge-m3`, which produces fixed 1024-dimensional vectors and supports mixed
  Thai/English Knowledge content.
- `docs/local-embedding.env.example` selects the existing
  `openai_compatible` embedding provider and a distinct
  `nexora-knowledge-bge-m3` Qdrant collection. Azure OpenAI and OpenAI remain
  supported and remain independent from the Agent's chat-completion provider.
- `docs/local-embeddings.md` covers startup, model installation, host versus
  Compose URLs, re-indexing, ACL validation, persistence, and operational
  constraints. Vectors are never migrated or mixed automatically.
- A real CPU Ollama container passed its health check, downloaded BGE-M3 into a
  persistent volume, and returned a 1024-dimensional vector for Thai synthetic
  text through `/v1/embeddings`. The product owner subsequently confirmed that
  Portal ingestion and retrieval with the local embedding configuration works
  end to end, including the requested cross-user/Team ACL, service restart, and
  document-deletion checks. Azure search/embedding fallback remains available
  by configuration and must continue to be covered when that deployment mode
  changes.

### Portable local runtime

- `Dockerfile.local` is a multi-stage image: Node 20 builds the frontend with
  the memory-safe production command, a disposable Python builder compiles any
  ARM64-only source dependencies, and the final Python 3.11 image runs
  Hypercorn as an unprivileged `nexora` user. Build tools and frontend source
  dependencies are not retained in the runtime image.
- `docker-compose.local-runtime.yml` combines the application, MongoDB, MinIO,
  Qdrant, and Ollama. It installs BGE-M3 and the configured local chat model
  through a one-shot service, waits for healthy dependencies, uses named
  volumes, keeps stateful APIs on the private Compose network, and binds the
  application and MinIO console to loopback by default.
- Docling is available through the optional `ocr` profile and must be selected
  by a managed document-processing profile at `http://docling:5001`.
- `docs/local-runtime.env.example` contains placeholders only;
  `docs/local-runtime.md` documents secret generation, first-admin bootstrap,
  safe stop/restart, persistence, smoke testing, and Azure VM constraints.
- MinIO startup no longer requires placeholder Azure Blob variables. Azure
  storage remains the default and now reports all missing Azure storage
  settings in one startup error when selected.
- The production entry point skips `azd env list` when
  `APP_RUNTIME_MODE=local`, so the Compose application consumes its injected
  environment without requiring Azure Developer CLI inside the image. The
  existing Azure-compatible local development path still loads the default
  `azd` environment. The direct local entry-point import and 38 focused
  runtime/configuration tests passed. A subsequent full service-free run was
  interrupted after it stopped making progress around 20%; the prior complete
  685-test result below remains the latest completed full regression.
- The local Compose profile disables the optional Azure Cosmos-native Chat
  History provider and enables the owner-isolated MongoDB history adapter. This
  prevents a clean local deployment from requiring `AZURE_COSMOSDB_ACCOUNT` at
  startup and synchronizes history across browsers for the same application
  user. Azure deployments may continue to enable the existing Cosmos history
  provider.
- The focused local-runtime/entry-point regression after this correction passed
  (`6 passed`), and `docker compose config` confirmed both history flags in the
  rendered application environment.
- The Compose schema, focused 48-test provider/runtime suite, 685-test
  service-free regression suite, multi-stage ARM64 image build, packaged
  frontend artifact, and Hypercorn import all passed. A destructive full-stack
  startup was intentionally not run against the developer's existing service
  volumes; the product owner still needs to run the documented clean-deployment
  smoke test.

### Local backup and restore — current working tree

- Branch `feature/local-backup-restore` starts from accepted checkpoint
  `c617141 feat: refine chat workspace and usage analytics`.
- `scripts/local_runtime_backup.py` provides `backup`, `validate`, and
  destructive `restore --confirm-restore` commands for the portable Compose
  runtime. It stops only the application writer when necessary and returns it
  to its previous running state.
- One versioned archive contains a logical gzip MongoDB dump, MinIO Knowledge
  objects with metadata/tags, and native snapshots for every Qdrant collection.
  The manifest allowlists components and records sizes, SHA-256 checksums,
  non-secret runtime compatibility values, and only a fingerprint of the
  Fernet key.
- Credentials, the environment file, `APP_DATA_ENCRYPTION_KEY`, bootstrap/API
  tokens, Ollama's reproducible model cache, browser history, and temporary Chat
  attachments are excluded. The deployment operator must protect the stable
  Fernet key separately.
- Restore requires matching database, bucket, configured Qdrant collection,
  embedding model/dimensions, and Fernet fingerprint. MinIO and Qdrant are
  restored before MongoDB metadata is restored with `mongorestore --drop`.
  Only Qdrant collections present in the backup are replaced; unrelated
  collections remain. The cross-product operation is not atomic; failure
  leaves the app stopped and requires rerunning the same validated archive.
- `app/backend/core/local_backup_io.py` performs bounded-memory MinIO archive
  streaming and Qdrant snapshot streaming. Qdrant multipart restore does not
  load the full snapshot into process memory.
- Unit coverage validates archive checksums/allowlists, rejects unexpected
  members, preserves MinIO metadata/tags while removing stale objects, replaces
  Qdrant collections from snapshots, and verifies bounded streaming upload.
  Focused validation passes (`7 passed`), the complete service-free backend
  suite passes (`777 passed, 1 deselected`), frontend TypeScript/build passes,
  and the local Compose schema renders successfully. A real backup/restore
  drill remains required on a disposable local runtime.
- See `docs/local-backup-restore.md` for operator commands, exclusions,
  compatibility requirements, and post-restore ACL/citation verification.

### Usage analytics dashboard — current working tree

- Branch `feature/usage-analytics-dashboard` starts from checkpoint `af326ba
  feat: add configurable AI guardrails`.
- Chat and Ask usage now records safe provider-neutral dimensions for Agent,
  provider, model/deployment, LLM profile, runtime, request mode, reasoning
  tokens, and per-stage model calls. Raw prompts and responses are not stored.
- Successful Knowledge ingestion records document-processing telemetry for all
  configured providers (including local parsers), with scope, provider/profile,
  file type, page count, and duration. This replaces the Azure Document
  Intelligence-only assumption for new records while retaining safe legacy
  totals.
- `GET /usage-analytics` performs aggregation on the backend and enforces three
  scopes: System requires `View system dashboard`, Team requires membership plus
  the new `View team dashboard` Team permission, and Personal is forcibly bound
  to the signed-in application user. Reporting periods are capped at 366 days.
- The Chat navigation now opens **Usage Analytics**, with System/Team/Personal,
  date, daily/weekly/monthly, Team, user, Agent, provider, and model filters.
  It separates LLM token and document-processing views and shows timelines and
  top breakdowns without returning raw usage records to the browser.
- The current working tree adds a **Cost (USD)** view and System Admin-only
  **Price catalog**. Immutable effective-dated versions support cloud input,
  cached-input, and output token rates or a Local AI TCO calculation based on
  depreciation, operations, power/PUE, cloud hourly cost, throughput, and
  utilization. Matching is most-specific then newest-effective. Retiring closes
  a version's effective period but preserves historical estimates. Missing
  rates remain explicitly Unpriced rather than becoming zero-cost.
- **Raw CSV** reuses the same System/Team/Personal authorization and filters and
  exports call metadata/tokens/cost without prompt or response content. **PDF
  report** exports the selected period's estimated USD summary, pricing
  coverage, and top models. THB conversion and provider-billing reconciliation
  are deferred.
- Existing records remain visible; historically absent dimensions appear as
  `Unknown`. Legacy OCR rows are excluded from Personal summaries because they
  did not store an immutable application user ID.
- Current focused cost/analytics/runtime validation passes (`50 passed`) and
  the memory-safe frontend production build passes. The earlier complete
  service-free run excluding the two environment-blocked app suites reaches
  `1072 passed`, `1 deselected`, and the same `7` stale
  `businessMetadata` ingestion/search expectations already documented below;
  none exercise usage pricing or exports. The local app image was rebuilt and
  recreated; container health is healthy, `/health/live` and `/health/ready`
  return HTTP 200, and the served production bundle contains Cost, Price
  catalog, Raw CSV, and PDF report controls. PDF generation uses `jspdf 4.2.1`;
  the initially evaluated 3.x release was rejected after its critical advisory.
  The final production dependency audit reports zero critical findings (the
  repository's existing lower-severity dependency backlog remains).

See `docs/usage-analytics.md`.

### Usage quotas — current working tree

- Hierarchical quotas were checkpointed as `89ddc72 feat: add hierarchical
  usage quotas`; the product owner manually accepted that slice. The current
  durable metering and Team member quota checkpoint is `fa3fe65 feat: add
  durable scoped usage quotas`.
- Provider-independent quota policies can be stored at System, Team, and User
  levels. Enabled limits merge System → Team → User using the smallest non-zero
  value; zero means unlimited at that level.
- The first enforceable limits are monthly LLM tokens, monthly processed
  document pages, and LLM requests per minute. Each hierarchy level is compared
  against usage in its own scope. Requests-per-minute uses atomic MongoDB
  fixed-window counters.
- Optional monthly token rules can target a configured provider or exact model
  profile and can apply to all requests, Chat, or Ask. Stable provider/profile
  IDs are used for enforcement; labels are snapshots only. All matching rules
  must pass, while the Overall limit automatically covers newly added models.
  Deleted provider/model targets remain visible as unavailable rules until an
  administrator removes them.
- Quotas are checked before Chat/Ask provider calls and before document
  extraction. A reached LLM quota returns 429; a reached document quota fails
  the persistent ingestion job before invoking its parser.
- System Admins configure System and per-User overrides under **Usage Quotas**.
  Team administrators with `Manage team permissions` configure their Team
  policy. To avoid a hidden Administration-only route, System Admins can switch
  **Entire system / Current team / Specific user** from the same page even when
  Team settings is open. Current monthly usage is shown beside each configured
  limit.
- Team policies also support a default monthly LLM-token allowance per member.
  A Team administrator can select a current member and set a `(team_id,
  user_id)` override that replaces that Team default without bypassing
  Team/System totals. The same user can therefore have different allowances in
  different Teams. Existing global User ceilings remain available to System
  Admins and continue to act as an additional ceiling.
- Monthly LLM enforcement now counts completed persisted events plus active
  request reservations. Document pages are still checked from completed jobs,
  because their authoritative page count may only be known after parsing.
  Document-page reservations, approval workflows, notifications, pricing/cost
  budgets, and immutable billing-period rollups remain follow-up work.
- Token totals include input, output, and reasoning tokens. Provider/model
  attribution applies to newly metered selected request profiles; old events
  remain in Overall totals, and exact per-call attribution for multi-model
  sub-agent runs and embeddings remains follow-up work.
- Subscription licensing is intentionally designed as a separate entitlement
  layer rather than being embedded in quota records. The approved direction for
  signed offline licenses, one-year terms, feature/capacity claims, grace and
  renewal behavior is recorded in `docs/product-backlog.md`.
- The current uncommitted metering slice assigns each Chat/Ask call a UUID,
  creates an expiring token reservation before provider execution, persists the
  final LLM usage synchronously and idempotently with that UUID, and finalizes
  the reservation. Duplicate active/completed request IDs are rejected. A
  failed usage write leaves a conservative 15-minute reservation instead of
  failing an otherwise successful response. Persistent ingestion-job IDs now
  make document-processing usage idempotent across recovery/retry.
- Quota status includes used/reserved amounts and 80/90/100 percent severity.
  Safe metadata-only threshold, block, and metering-failure events are retained
  for 90 days and displayed in the quota Portal. Raw prompts and responses are
  not written to these records.
- Remaining metering work before contractual billing includes exact
  per-model-call/sub-agent and embedding attribution, page reservations,
  provider reconciliation, notifications, and immutable period rollups.
- Focused quota/config/analytics/ingestion validation passed (`186 passed`), the
  complete service-free suite passed (`767 passed, 1 deselected`), frontend
  TypeScript validation passed, and the memory-safe production build passed.
  The known repository PDF fixture that yields no local text sections remains
  outside this service-free run under the `data_integration` marker.

See `docs/usage-quotas.md`.

### Settings navigation

- Checkpoint `66d0595 feat: organize settings navigation` starts from the
  accepted durable quota checkpoint `fa3fe65`, so the previous horizontal-tab
  interface remains easy to recover or compare.
- The settings dialog now uses stable page identifiers and a categorized,
  collapsible desktop sidebar instead of one overflowing horizontal tab row.
  Team pages are grouped under **People & access**, **AI workspace**, and
  **Governance**; authorized platform pages are visually separated under
  **System administration**.
- With no active Team, the same shell presents Administration-oriented groups
  and labels the unassigned integration page **Integration catalog**. With a
  Team it is labeled **Team integrations**.
- Small screens use one grouped Settings-section selector rather than the
  sidebar. Existing page components, permission checks, backend routes, and
  creation flows are unchanged. Creating a Team still moves directly to Data
  access, now by a stable page key rather than a fragile tab index.
- The navigation shell restores the content gutter previously supplied by
  `TabPanel` for pages that rely on it, while avoiding double padding for
  Integrations, Guardrail Policy, and Usage Quotas, which own their content
  spacing. This keeps page headings and primary actions away from dialog edges
  across every current menu.
- Frontend TypeScript validation and the memory-safe production build passed.
  The product owner manually accepted the Settings Navigation layout and page
  gutters before checkpointing.
- The current working tree removes the nested horizontal tabs from the former
  **User directory** page. **Teams**, **Users**, and **User permissions** are
  grouped under one collapsible **Organization** menu, while **Sign-in &
  authentication** remains a separate final entry under **System
  administration**. Team-scoped settings are grouped first under the actual
  Team name (with ellipsis and a full-name tooltip), followed by AI Workspace,
  Governance, Organization, and System Administration; all groups start
  collapsed whenever Administration opens. The Teams list has
  one primary **Manage** action that opens the existing Team Settings workspace;
  member management remains in **Members**, while rename moves to the Team
  Settings title and delete stays in the row overflow menu. This removes the
  duplicate View/Edit/Manage Members workflows without changing their backend
  authorization contracts. TypeScript validation, the memory-safe production
  build, and the complete service-free backend suite (`860 passed, 1
  deselected`) passed; the rebuilt local application container is healthy.
- The settings header now makes the active context explicit with distinct
  **TEAM WORKSPACE** and **SYSTEM ADMINISTRATION** treatments, a scope chip, and
  destination-oriented switch actions such as **Switch to system
  administration** and **Return to Presale team**. This is presentation-only;
  the existing Team and System authorization boundaries remain unchanged.

### System Health

- System Administrators have a **System administration → System health** page
  backed by `GET /admin/system-health`. It loads on entry and refreshes only on
  explicit request; there is no continuous browser polling. It shows a
  secret-free snapshot of CPU, memory, disk, application RSS, core services,
  aggregate integration health, and ingestion/attachment queues and workers.
- MongoDB and configured local MinIO, Qdrant, Ollama, and Integration Controller
  endpoints receive short read-only liveness probes. Azure and other remote
  clients are reported as initialized/configured rather than making potentially
  costly provider calls on every refresh. Full host metrics, time-series,
  alerting, and externally hosted outage detection remain follow-up work; see
  `docs/system-health.md`.
- Focused System Health tests pass (`5 passed`), the complete service-free suite
  passes (`874 passed, 1 deselected`), and the frontend TypeScript/production
  build passes.

### Production TLS ingress

- `docker-compose.local-tls.yml` is an opt-in overlay for the portable local
  runtime. It adds an Nginx gateway on ports 80/443, redirects HTTP to HTTPS,
  proxies streaming/API traffic to the private application service, and mounts
  operator-supplied `fullchain.pem` and `privkey.pem` files read-only from a
  directory outside the repository.
- The gateway accepts TLS 1.2/1.3, adds baseline HSTS, MIME-sniffing,
  same-origin framing, referrer and browser-permission headers, disables
  response buffering for Chat streams, and retains the base application's
  loopback-only port for host maintenance. Stateful services remain private.
- Enabling the TLS overlay also registers its internal Nginx liveness endpoint
  with System Health, where it appears as **HTTPS gateway · Nginx**. The base
  runtime omits this component when the overlay is not enabled. Certificate
  expiry inspection and warning thresholds remain follow-up work. The combined
  System Health/TLS regression suite passes (`8 passed`) and the merged Compose
  schema exposes the probe only on the private runtime network.
- Certificate issuance/ACME automation, physical firewall/DNS configuration,
  an HttpOnly Local Auth cookie/BFF flow, and product entitlement licensing are
  deliberately separate follow-up slices. See `docs/production-tls.md`.
- The focused TLS/Compose tests pass (`2 passed`), the complete service-free
  backend suite passes (`876 passed, 1 deselected`), the frontend production
  build passes, the merged Compose schema renders, and a temporary real Nginx
  container passed HTTPS proxy, security-header, and HTTP-redirect smoke tests.

### Product licensing foundation

- `core/licensing.py` defines version 1 entitlement claims and a deterministic,
  side-effect-free evaluator for unlicensed, active, grace, expired, revoked,
  and invalid states. Claims cover stable license/customer/product/issuer/key
  identifiers, edition, timezone-aware validity, bounded grace, feature flags,
  capacity ceilings, and optional stable installation binding.
- This slice performs schema validation only after a future caller has verified
  a license document. It deliberately provides no signature verifier,
  persistence, Portal import/status API, feature gates, or enforcement, so an
  unsigned document cannot accidentally become an authorization boundary and
  existing installations do not change behavior.
- The focused deterministic licensing suite passes (`20 passed`), the complete
  service-free backend suite passes (`896 passed, 1 deselected`), Ruff passes
  for the initial Python files, and the frontend production build passes.

The offline license foundation gives System Admins a
**System administration → License** page showing a stable MongoDB-backed
Installation ID and safe status. They can start one 14-day Trial or import an
`NX1` offline license. Imports verify an Ed25519 signature against a bounded,
rotatable read-only public-key directory before validating product, period,
features, capacities, and installation binding. The raw license is Fernet
encrypted, never returned to the Portal, and excluded from metadata-only
365-day Trial/import audit events. `scripts/license_key_tool.py` generates
vendor keypairs and signed license files but is excluded from the application
image; the private signing key must remain outside this repository and customer
deployments. The newer Named User/runtime-entitlement slice described near the
top of this handoff makes verified commercial licenses authoritative while
leaving unlicensed and Trial installations non-blocking. See
`docs/licensing.md`.
- Focused license schema, signature, persistence, route, and issuer-tool tests
  pass (`33 passed`); the complete service-free backend suite passes (`909
  passed, 1 deselected`), Ruff passes for the focused licensing modules and
  tests, the frontend production build passes, and the local Compose schema
  renders with the read-only public-key mount.
- Post-checkpoint validation against the real local MongoDB runtime found that
  PyMongo returns stored UTC Trial timestamps without `tzinfo`. The status path
  now normalizes only persisted naive timestamps as UTC, while explicit caller
  timestamps remain strict. The Portal also reports a controlled HTTP error
  instead of exposing a JSON parse error when an upstream response is HTML.
  Focused regression tests pass (`34 passed`), the frontend production build
  passes, and the live stored Trial evaluates as active. The full suite reached
  `910 passed` with one unrelated data-integration failure where a repository
  PDF fixture produced no text-splitter sections.

### Chat workspace polish

- Checkpoint `c617141 feat: refine chat workspace and usage analytics` starts
  from the accepted Settings Navigation checkpoint `66d0595`.
- The shared Chat/Ask context selector now presents Agent, model, active Team,
  and selected data scope together, with a visible Change affordance. Selection
  state, authorization, and request payload behavior are unchanged.
- The Chat sidebar retains all existing permission checks and actions while
  grouping them into **Workspace**, **Management**, and **Insights**. Empty
  Management sections are not rendered, and chat history has an explicit
  **Recent chats** heading.
- Users without Team/System analytics permission see the dashboard entry and
  dialog as **My Usage**. Personal scope continues to be enforced by the
  backend and no longer renders the redundant Users breakdown; Models, Agents,
  and the current user's own Team attribution remain available. Authorized
  Team/System analytics retain the broader Usage Analytics views.
- Document Processing analytics now has domain-specific Provider, Profile,
  File type, and Document scope filters and breakdowns. Authorized Team/System
  views add By User, and System view adds By Team. Personal scope omits both
  identity breakdowns. Legacy records without an immutable application user
  remain excluded from Personal scope and are labeled `Unknown / legacy` in
  authorized aggregate views rather than being matched from historical email.
- The empty Chat state is more compact and the composer/context spacing is
  tightened without changing Chat, attachment, Vision, history, or RAG logic.
- Frontend TypeScript validation and the memory-safe production build pass.
  Focused usage analytics, route authorization, document usage, and quota tests
  pass (`29 passed`).
  The product owner manually accepted the expanded/collapsed sidebar, scoped
  My Usage/Usage Analytics behavior, and document-processing breakdowns before
  checkpointing.

### Product manuals

- `docs/user-manual.md` and `docs/admin-manual.md` are the stable English
  user-facing manuals, first established against the 2026-09-08 interface.
  They document current navigation, permission-dependent visibility, fields,
  examples, safety notes, troubleshooting, and links to specialist guides.
- `docs/NexoraAI-User-Manual.docx` and
  `docs/NexoraAI-Administrator-Manual.docx` are the formatted Word deliverables.
  They include screenshot placeholders rather than environment-specific images.
  Regenerate them with `.venv/bin/python scripts/build_manual_docx.py` whenever
  either Markdown source changes. `tests/test_manual_docx.py` verifies that both
  packages remain readable, retain their expected placeholders, and keep TOC
  and page-number fields inside OOXML runs for Microsoft Word compatibility.
- When the product owner says **update manual**, update these existing files in
  place according to the affected audience. A feature that changes both the
  user workflow and its administration must update both manuals. Keep examples
  fictitious and never copy credentials, raw prompts, tool output, or customer
  data into documentation.
- Prefer exact current UI labels and text-based procedures. Screenshots are
  optional release assets and must be refreshed when labels/layout change; they
  are not the primary source of truth.

### Governed Live Web Search — Phase 2.1

- LangGraph Agents can opt into a read-only `search_web` tool backed by a
  provider-neutral adapter. Brave Search API and SearXNG are supported.
- Web Search is now a native Integration with encrypted credentials, secret-free
  API projections, CRUD, live Test, System-to-Team assignment, Team-scoped Agent
  selection, unified Integration inventory, and System Health visibility.
  Environment configuration remains a backward-compatible fallback only for
  legacy Agents without a managed connection ID.
- Save-time and runtime checks both reject disabled, missing, unassigned, or
  cross-Team connection IDs. Agent Catalog snapshots strip the selected
  connection ID while retaining the declared Web Search dependency.
- Every enabled Agent must have a non-empty domain allowlist. Returned URLs are
  normalized, post-filtered to exact domains or their subdomains, deduplicated,
  stripped of fragments, and bounded to 1–10 results and a 1–30 second timeout.
- Search results contain current external titles, URLs, snippets, optional
  publication dates, and the UTC search timestamp. They are treated as
  untrusted tool output, pass through the existing guardrail/tool-policy path,
  require URL/date citations, and are not persisted to Knowledge.
- Focused Web Search, catalog, Agent security/runtime, and health validation
  passes (`94 passed`); the production frontend build passes. The service-free
  backend suite passes `1030` tests with one unrelated workspace PDF fixture
  failure in `test_sentencetextsplitter_list_parse_and_split`. A live provider
  smoke test still requires a deployment-owned Brave key or SearXNG endpoint.

## Other next work

### Near-term document work

1. Add a production malware-scanner adapter and make its deployment policy
   explicit before accepting untrusted documents outside development.
2. Continue the requirement-to-Knowledge-evidence matrix with long-document
   batch evaluation, durable validated row JSON, and progress/retry. CSV/XLSX
   export for the current synchronous matrix is implemented.
   Then add per-model vision/OCR routing in both runtimes and speech
   improvements. See `docs/product-backlog.md`.

### Platform roadmap

- **Immediate next slice:** finish the `2.3.0` production acceptance gate. The
  isolated MongoDB/MinIO/Qdrant backup and destructive restore drill passed on
  2026-09-15; live deployment upgrade, public TLS, and real-IdP SAML acceptance
  remain. See `docs/release-readiness-2.3.md`. Then design verified-channel
  forgotten-password recovery and decide
  whether production deployments should move the local bearer from
  `sessionStorage` to an HttpOnly cookie/BFF flow before production hardening.
- Docker Compose for the complete application, persistent volumes,
  health/readiness, secret injection, tested backup/restore, and then
  Helm/Kubernetes.
- AI guardrails.
- Agent Invocation API follow-up: OpenAPI/SDK publication, webhooks,
  cancellation, true token-delta streaming, and optional enterprise gateway
  integration.
- Extend usage analytics with a versioned pricing catalog, estimated cost,
  budgets/alerts, CSV/Excel export, scheduled reports, tool/error/latency
  telemetry, retention rollups, and high-volume database indexes. The
  versioned USD price catalog, estimated cost/coverage, raw CSV, and PDF report
  are now implemented in the working tree; provider billing reconciliation,
  THB policy, budgets/alerts, Excel, and scheduled reports remain.
- Shared time/token budgets across a delegation tree, persisted LangGraph
  checkpoints, and audit retention/index policies.

The guardrail/API/dashboard discussion order is documented in
`docs/product-backlog.md`.

## Critical known limitations and risks

- **Admin authorization:** OCR and the Team member/Data Group/role-permission
  routes described above enforce authorization server-side. Continue auditing
  Agent, mail, messaging, external database, and other newer management routes
  that still use only the generic authenticated decorator or UI visibility.
- **OCR routing:** automated tests cover precedence, conflicts, fallback and
  override authorization, but live Personal/Team/Global uploads with multiple
  providers still require manual smoke testing before checkpointing.
- **Ingestion worker:** jobs and leases are persistent, but execution still runs
  inside the web application. Use a dedicated queue/worker before high-volume
  horizontal scaling or extraction calls that can exceed the one-hour lease.
  Graceful shutdown returns owned jobs to the queue immediately; a hard kill
  waits for lease expiry. No automatic ingestion-job retention/TTL policy is
  configured yet.
- **Local mode:** local authentication, MongoDB metadata, and MinIO Knowledge
  object storage now have provider-backed first slices, but vector search/RAG
  and complete deployment packaging remain Azure-dependent. This is not yet a
  fully local product.
- **Tool-capability probes:** detection is a live request and can consume a small
  number of tokens per model. Rate limits or ambiguous provider errors produce
  `unknown` rather than incorrectly disabling tools. Re-test after changing a
  model name, deployment, provider version, or compatibility gateway.
- **Write tools:** mail and messaging execute automatically when allowed. Keep
  narrow bindings, recipient/target constraints, tool policies, and audit.
- **MCP/REST SSRF:** private REST targets are blocked unless
  `ALLOW_PRIVATE_INTEGRATION_ENDPOINTS=true`. Enable this only for trusted
  container-network integrations.
- **Secrets:** changing or losing `APP_DATA_ENCRYPTION_KEY` makes stored provider,
  database, MCP, mail, messaging, OCR, and managed Entra credentials unreadable.
- **Local-auth hardening:** local bearer tokens are opaque, persisted only as
  hashes server-side, and stored in browser `sessionStorage`, but they remain
  sensitive to a successful same-origin XSS attack. Production deployment must
  enforce HTTPS and should evaluate an HttpOnly-cookie/BFF flow. MFA and
  self-service password recovery are not implemented yet.
- **Paddle resource usage:** the CPU image and first model download are large;
  pin versions/digests and bake/cache models for production.
- **Frontend bundle:** the existing vendor chunk is large and requires a larger
  Node heap for reliable production builds.
- **Chat attachments:** request-local images still support only the Legacy
  vision runtime. Private document storage, native extraction, TTL cleanup, and
  Legacy/LangGraph temporary text retrieval and composer upload/progress/remove
  behavior, private ACL-checked temporary citation opening, scanned-document OCR
  routing, and restart recovery exist. LangGraph image messages and a production
  malware scanner remain pending.
- **Cosmos/Mongo compatibility:** PyMongo may warn when connected to Cosmos DB;
  avoid assuming every MongoDB feature is supported.
- **Dirty diff size:** some frontend files contain large formatting/line-ending
  changes from earlier work. Avoid broad formatting and review functional hunks
  carefully before checkpointing.

## Configuration and secrets

Required for every feature storing application-managed secrets:

```bash
APP_DATA_ENCRYPTION_KEY=<stable Fernet key shared by every replica>
```

Generate once, store in Dev Container/Docker/Kubernetes secret management, and
do not commit the value:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Useful development settings include:

```bash
# Per-Agent runtime selection unless explicitly overridden.
AGENT_RUNTIME_MODE=per_agent

# Required only when trusted Docker-network REST integrations use private IPs.
ALLOW_PRIVATE_INTEGRATION_ENDPOINTS=true

# Optional embedded Docling; service mode is preferred.
INSTALL_LOCAL_OCR=true
```

Do not put real credentials in this file or examples.

## Validation status

Latest Guardrails regression on 2026-09-02:

```text
36 passed
```

This focused suite covers deterministic secret/PII/content checks, policy
inheritance, cross-chunk redaction, untrusted tool output, and Team policy
authorization. The complete service-free backend regression also passed:

```text
731 passed, 1 deselected
```

Frontend TypeScript checking and the memory-safe production build passed. The
build retains the existing large-vendor-chunk warning.

The product owner manually verified graceful-stop recovery of an in-progress
Knowledge ingestion job on 2026-08-22. A legacy job left with the former
one-hour lease was reset only after confirming no backend worker was running;
the restarted service then resumed processing successfully.

The product owner manually verified the account-menu full-name display,
self-service profile editing, and Local current-password change flow on
2026-08-23.

The product owner also confirmed the Local-only and hybrid Local+Entra
authentication acceptance flow, including the relevant access-control behavior,
on 2026-08-23.

Latest service-free backend regression on 2026-09-01 after the unassigned
integration catalog and target-Team consistency slice:

```text
695 passed, 1 deselected
```

Command:

```bash
.venv/bin/pytest -q -m 'not azure and not external and not data_integration'
```

The broader service-free run reached `680 passed` but one data-integration test
failed because it iterates every local `data/*.pdf` file and one current PDF is
image-only or otherwise yields no text through `pypdf`. This is unrelated to
the embedding configuration and the local data file was not modified.

The focused Knowledge storage provider, startup configuration, content,
ingestion-job, and legacy upload regression passed:

```text
55 passed
```

The MinIO Compose schema passed with placeholder credentials. A disposable
MinIO container also passed bucket creation, Team-scope upload/read/list,
processing-tag read/update, and delete through the real SDK; its temporary
container, network, and volume were removed afterward. Full browser-level
Personal/Team/Global ACL and citation smoke testing remains pending. The
product owner additionally confirmed on 2026-08-24 that the application starts
with MinIO enabled and the exercised Knowledge workflow operates normally.

The focused Qdrant/search/configuration/ACL/ingestion regression passed:

```text
93 passed
```

Ruff passed for the changed Python files. Targeted mypy remains blocked by the
existing optional Docling import stubs and by the repository's Python 3.9 mypy
target parsing Python 3.10 syntax in the installed AnyIO dependency. Frontend
typecheck and the memory-safe production build passed after the Qdrant config
surface was added.

Latest focused evidence-matrix, attachment retrieval, Agent RAG, and document
validation regression:

```text
63 passed
```

Latest focused effective-access and authentication-filter regression:

```text
45 passed
```

Latest focused local/Entra authentication, password/session, effective-access,
profile-boundary, and usage validation:

```text
54 passed
```

The current profile, Team-state, upload-limit, and local MongoDB slices also
passed the memory-safe TypeScript/production build. Focused application config,
effective-access, local MongoDB connector/Compose contract, and
local-authentication validation passed:

```text
54 passed
```

An unfiltered `.venv/bin/pytest -q` run reached `617 passed` but the single
`data_integration` splitter test failed on a repository `data/` PDF whose local
parser returned no text sections. The supported service-free command above
passes; no user data file was modified or removed to mask that dataset-specific
failure.

Latest focused provider capability, Chat attachment, configuration, and mocked
route/vision regression:

```text
66 passed
```

Latest focused private attachment storage, retention, extraction, index,
retrieval, prompt-boundary, route, and LangGraph RAG validation:

```text
99 passed, 8 deselected
```

Command:

```bash
.venv/bin/pytest -q tests/test_attachment_cleanup.py tests/test_attachment_extraction.py tests/test_attachment_retrieval.py tests/test_attachment_store.py tests/test_chat_attachment_extraction_lifecycle.py tests/test_chat_attachment_index.py tests/test_chat_attachment_metadata.py tests/test_chat_attachments.py tests/test_chat_document_attachment_routes.py tests/test_document_attachments.py tests/test_agent_runtime.py -k 'attachment or rag'
```

Latest focused attachment extraction recovery, OCR routing, and document
processing validation:

```text
62 passed
```

Latest focused private attachment and persistent ingestion lifecycle validation:

```text
26 passed
```

Latest focused ingestion/document-processing, splitter, and search-metadata validation:

```text
79 passed, 1 deselected
```

Latest focused LLM provider/model-capability validation:

```text
18 passed
```

Frontend typecheck and the memory-safe production bundle passed. Use:

```bash
cd app/frontend
npx tsc --noEmit
NODE_OPTIONS=--max-old-space-size=3072 npm run build:memory-safe
```

For memory-constrained local startup, `npm run build:memory-safe` omits source
maps while producing the same runtime bundle. This completed with a 3 GB Node
heap after the source-map build was killed twice during chunk rendering.

The full source-map build remains available as `npm run build`, but the latest
4 GB attempts were killed by container memory pressure during Vite chunk
rendering. Local start scripts therefore use the validated memory-safe command.

Compose schemas passed:

```bash
docker compose -f docker-compose.ocr.yml config
docker compose -f docker-compose.ocr.yml --profile paddleocr config
NEXORA_MONGO_ROOT_USERNAME=test-root \
NEXORA_MONGO_ROOT_PASSWORD=test-root-password \
NEXORA_MONGO_APP_USERNAME=test-app \
NEXORA_MONGO_APP_PASSWORD=test-app-password \
docker compose -f docker-compose.local-mongodb.yml config
MINIO_ACCESS_KEY=test-access \
MINIO_SECRET_KEY=test-secret \
docker compose -f docker-compose.local-storage.yml config
docker compose --env-file docs/local-vector.env.example -f docker-compose.local-vector.yml config
docker compose --env-file docs/local-embedding.env.example -f docker-compose.local-embedding.yml config
```

Known non-blocking warnings:

- Azure Monitor imports deprecated `pkg_resources` through an upstream package.
- Vite reports an existing large vendor chunk.
- `npm install` currently reports 18 dependency audit findings (1 low, 9
  moderate, 8 high). No broad or breaking `npm audit fix` was applied as part
  of the focused math-rendering slice.
- PyMongo can emit a Cosmos DB feature-compatibility warning.

## Manual smoke-test checklist before the next checkpoint

- As System Admin, send Chat/Ask requests through two Agents/models and index
  documents with two processing profiles. Open **Usage Analytics**, verify
  System/Team/Personal totals, change date bucket and all dimension filters,
  and confirm old rows show `Unknown` rather than disappearing. Assign `View
  team dashboard` to one Team role and verify that user sees only that Team;
  verify a user without it receives 403 and My usage cannot be broadened with a
  different user ID. Confirm the analytics records contain no prompt, response,
  extracted text, credentials, or tool output.
- As a System Admin, open **Administration → Guardrail Policy**, save a System
  policy with PII output `Redact`, then open a Team's **Guardrail Policy** and
  save a stricter PII input `Block` policy. Configure an Agent with weaker
  `Allow` values and verify the effective runtime still blocks a valid PII test
  value in input and redacts an email/telephone number in output. Confirm a
  Team user without `Manage agents` receives 403 from the Team guardrail API.
  Repeat one blocked English and Thai high-confidence unsafe instruction and
  one ordinary safety-policy question to check the intended precision. Finally,
  confirm **Agent Audit** contains only detector/category/count/outcome metadata
  and no submitted PII, prompt, or model response.

- Follow `docs/local-knowledge-storage.md`, start MinIO with newly generated
  credentials, and run the backend with `KNOWLEDGE_STORAGE_PROVIDER=minio`.
  Confirm `/config` reports `minio`; upload, index, list, cite, and delete one
  Personal, Team, and Global document; restart both services without deleting
  the named volume; then verify persistence and that an unauthorized user
  cannot retrieve a Team source. Azure mode must still pass the corresponding
  upload/citation smoke test. No Azure-to-MinIO copy is automatic.
- Follow `docs/local-vector-search.md`, start Qdrant, and run the backend with
  `KNOWLEDGE_SEARCH_PROVIDER=qdrant`. Re-index unique Personal, Team, and Global
  documents; verify retrieval, citations, restart persistence, deletion, and a
  denied cross-Team/Data Group query. Switching back to `azure` must retain the
  existing Azure AI Search behavior.
- Follow `docs/local-embeddings.md`, start Ollama, install BGE-M3, then load the
  local vector settings followed by the local embedding settings. Re-index into
  `nexora-knowledge-bge-m3`; confirm `/v1/embeddings` returns 1024 dimensions
  and repeat the Personal/Team/Global, citation, restart, deletion, and denied
  cross-Team/Data Group checks. Do not reuse a collection created by another
  embedding model.

- Follow `docs/local-mongodb.md` with two newly generated passwords. Confirm the
  Compose service becomes healthy and the database-scoped application user can
  ping `nexora`. Start the backend with that `MONGO_URI`, create a test Team and
  Data Group, restart the backend and MongoDB container without deleting the
  named volume, and confirm the records remain. Then change a Local password
  and exercise one document-processing restart to verify sessions and job
  recovery use the local database. Do not run `down --volumes` after creating
  data that must be retained.
- Start with `LOCAL_AUTH_ENABLED=true`, a stable
  `APP_DATA_ENCRYPTION_KEY`, and a temporary `LOCAL_AUTH_BOOTSTRAP_TOKEN`.
  Create the first administrator from Login, remove the bootstrap token and
  restart. Verify local sign-in survives the restart; five bad passwords lock
  the account; User Management can create a local user; password reset signs
  out that user's existing session; Team/Data Group selection and citations
  obey the same ACLs as Entra. As the local administrator, save valid Entra
  settings in **Users & Access → Authentication**, reload, verify both login
  methods, then verify **Use environment settings** restores the environment
  configuration. Open the account menu and verify the full name and sign-in ID
  are distinct, update only the editable My profile fields, and confirm account
  IDs/privileges remain read-only. For a Local user, reject a wrong current
  password, change to a different 12+ character password, verify all previous
  Local sessions are rejected, and sign in with the new password. Confirm an
  Entra-only profile shows Microsoft-managed password guidance. Perform this
  over HTTPS outside local development.
- Chat/Ask normal text paste remains unchanged. In **Agent Management → Agent
  Info → Message attachments**, verify image input cannot be enabled for a
  non-Vision model or LangGraph runtime. With both Agent policies off, confirm
  the paperclip is hidden. Enable image input, then paste, select, and drag/drop
  a supported image and verify preview/removal, image-only send, and limits. In
  Chat, confirm sent thumbnails and filenames remain on the correct user turn
  during loading and after the answer, and that Retry resends the same image.
  Confirm a reload/history restore does not persist the inline image bytes.
- With Legacy vision enabled, verify the real model uses the attached image and
  that the attachment is not shown as a Knowledge citation or raw data URL in
  prompt diagnostics. Verify both streamed Chat and non-streamed Ask.
- In **Admin Management → LLM Providers**, run Test for at least one real
  vision-capable managed model. Confirm the Provider card displays the Vision
  tag and the composer updates without a browser refresh. Select the profile on
  a Legacy Agent, enable image input in Agent Management (including while
  Agentic Retrieval was previously on), and verify it works without setting `USE_GPT4V` or
  `AZURE_VISION_ENDPOINT`. Reload Chat after changing the Agent profile and
  confirm it uses the backend profile rather than a stale locally cached Agent.
- Disable image input on the Agent and verify pasted/dropped images are not
  accepted. With a LangGraph Agent, verify the management switch is disabled
  rather than silently sending or ignoring an image.
- Verify Answer rendering with `$x^2$`, `$$\\frac{1}{2}$$`, `\\(x+y\\)`, a raw
  `\\sqrt{147}` embedded in Thai prose, and the nested raw expression
  `3\\sqrt{147} - 7\\sqrt{\\frac{1}{27}}`. Confirm the same commands remain
  literal inside a fenced code block.
- Enable `CHAT_ATTACHMENT_STORE=local|azure` and its required settings, then use
  the shared Chat and Ask attachment button with a native-text PDF plus TXT,
  DOCX, PPTX, XLSX, CSV, or Markdown samples. Confirm files are not uploaded at
  selection time; after Send, verify Uploading → Processing → Ready feedback,
  the user turn keeps the filenames, and the answer/data points cite the
  sanitized filename and page/section. Test remove before Send, Retry after a
  transient request error, New Chat during processing, 25 MB/10-document limits,
  an unsupported extension, and an image-only PDF (`ocr_required`). Repeat with
  a LangGraph Agent whose Knowledge Search is Disabled and verify only the
  selected temporary documents are searched. Click a temporary PDF citation and
  verify the private viewer opens the cited page; a different conversation or
  expired attachment must return 404. Disable document attachments on the Agent
  and verify the picker no longer accepts documents while image input can remain
  independently enabled.

- Azure startup, Personal/Team/Global upload, search, deletion, and citations.
- Open **Team settings** for two different Teams and confirm Members, Data
  access, and Roles & permissions always remain on the Team named in the dialog
  header. Create one Entire team Data Group and one Selected users group; verify
  the access badges and member identities, then confirm an assigned member sees
  both in Chat/Ask while another Team member sees only the Team-wide group.
  Confirm a user without the relevant management permission cannot create,
  edit, or delete the group through a direct API request. Verify a Team
  permission editor cannot grant a System permission or change `is_sys_admin`.
- OCR routing precedence for Personal/Team/Global, Auto selection, authorized
  manual override, conflict rejection, Explain Route, and legacy/system fallback.
- Persistent job stages for Personal/Team/Global, selected provider/profile/rule,
  controlled failure and Retry, page refresh persistence, immediate recovery
  after a graceful restart, and lease-expiry recovery after a hard kill. Confirm
  Indexed leaves Recent after about one minute while Indexed Time remains visible
  in the relevant file list.
- At least one Agent per OpenAI/Gemini/Ollama provider and a tool-capable model.
- Run LLM Provider Test for every configured model and verify supported models
  stay enabled, unsupported switches become disabled, and ambiguous failures
  remain `unknown` rather than being forced off.
- LangGraph RAG Auto/Always/Disabled and Legacy rollback.
- Database schema-first query and full-dataset chart aggregation.
- Managed MCP discovery, Datadog invocation, allowlist, timeout, and audit.
  Create separate Datadog connections for two Teams, verify each Team can list,
  bind, test, and invoke only its own connection, and confirm a direct
  cross-Team connection ID is rejected. For a pre-existing unassigned MCP
  connection, remove any legacy Agent binding before using **Assign team**.
- Configure a managed Azure connection as System Admin and connect the official
  Draw.io hosted endpoint to one Team. Confirm enabling Azure creates exactly
  one connection-specific container, disable stops it, re-enable/restart
  reconciles it, and delete removes it. Assign both connections to a LangGraph
  Agent and request a diagram for one small resource group. Confirm Azure
  Test/runtime report write-oriented tools as blocked, the Azure identity cannot
  modify resources, the Draw.io output contains only returned resources with
  their resource IDs in metadata, and another Team cannot list or invoke either
  connection.
- Sub-agent delegation, cycle/depth denial, and trace linkage.
- Mail read/send and messaging send against approved test accounts/channels.
- Docling scanned Thai PDF/image ingestion and unique-token RAG retrieval.
- PaddleOCR General OCR and Layout Parsing after the first model download.
- Google Document AI test and one document against a least-privilege test
  processor.
- Restart containers and verify managed configurations survive.

## Suggested Codex CLI continuation prompt

```text
Read AGENTS.md and docs/CODEX_HANDOFF.md completely. Preserve the working tree
and do not discard unrelated changes. Validate the managed Azure MCP slice with
a verified digest of the official image and a least-privilege test tenant. Run
the enable, Test, Azure inventory to Draw.io, disable, restart/reconcile, and
delete lifecycle. Preserve read-only enforcement, Team ownership, encrypted
secrets, and metadata-only lifecycle audit. Do not add Azure write/provisioning
tools until an architecture-schema, IaC What-If, and explicit approval workflow
have been designed.
```

## 2026-10-12: External Knowledge Set 3 — hybrid metadata profiles

Implemented a provider-neutral hybrid metadata foundation for Team Knowledge:

- immutable/server-derived security context: Team, Data Groups, exposure/publication context and `Audience`
- reusable Team-scoped Product Knowledge profile with a pinned version
- normalized business values validated server-side and stored on the ingestion job
- External Data Group uploads now require a metadata profile
- metadata profile/version, searchable display text and normalized `key=value` pairs flow into Azure AI Search and Qdrant payloads
- Qdrant lexical fallback also considers `businessMetadataText`
- Team Knowledge upload UI can provision/select Product Knowledge v1 and renders its fields dynamically

Security contract: metadata remains descriptive and never grants ACL access or publishes an External Data Group. Team upload now also verifies `Manage team uploads` and server-side Data Group ownership.

Current Product Knowledge fields: product family/model, brand, document type, language, document version, lifecycle status, effective date and search keywords.

Design decision: use a hybrid model rather than fixed-only or free-form-only metadata. Keep core security fields fixed; add future versioned customer profiles through the same typed field model. The current UI intentionally provisions only the governed Product Knowledge template; a general profile designer/approval workflow is follow-up work.

Reference: `docs/knowledge-metadata-profiles.md`.

Validation:

- focused metadata + ingestion tests: `12 passed`
- Python compile: passed
- TypeScript `npx tsc --noEmit`: passed
- frontend production build: passed
- Docker local-runtime rebuild: passed; app HTTP and container health are healthy
- broad service-free command reached `223 passed` before it was interrupted because an existing app-startup test attempted a real unavailable MongoDB connection and waited on repeated connection timeouts; no test failure was observed

## 2026-10-19: Provider-neutral observability readiness

Datadog installation is deliberately deferred. The portable runtime now starts
with `OBSERVABILITY_PROVIDER=none`, JSON logs enabled, and no Datadog Agent,
API key, socket mount, vendor SDK, or outbound telemetry dependency.

Implemented readiness surfaces:

- detail-free public `/health/live` and MongoDB-backed `/health/ready`
- provider-neutral OpenTelemetry selection: `none`, `otlp`,
  `azure_monitor`, and backward-compatible `auto`
- content-free `agent.run` and `tool.execute` spans plus existing HTTP,
  outbound HTTP and OpenAI-compatible instrumentation
- trace/span correlation on metadata-only Agent Audit records
- JSON log envelopes with service/environment/version and active trace IDs
- portable Compose health check moved from `/config` to `/health/live`

The observability layer forces GenAI message-content capture off and does not add
prompts, responses, tool arguments/output, credentials, Knowledge, attachments
or actor identifiers to telemetry. `docs/observability-readiness.md` defines
the runtime contract. `docs/datadog-monitoring.md` is the deferred installation,
verification and rollback guide for a private Docker host/on-prem-style VM.

The Knowledge metadata-profile slice is paused by product-owner decision and
remains backlog. Do not expand it until its user workflow is revisited.

Validation for this slice:

- focused observability/system-health/Agent-runtime tests: `32 passed`
- Python compile and focused Ruff checks: passed
- TypeScript `npx tsc --noEmit`: passed
- frontend production build: passed (existing vendor chunk-size warning only)
- portable Compose configuration and production application image build: passed
- broader service-free suite: `1075 passed`, `1 deselected`, `7 failed`; all
  seven failures are stale expectations in the separately paused Knowledge
  metadata-profile slice (`businessMetadata` and new index field counts), not
  failures in observability readiness

## 2026-11-20: P1.1 Generic BYO AI Gateway

Branch `feature/byo-ai-gateway` adds a deployment-wide, provider-neutral AI
Gateway policy above the existing managed LLM connections:

- Built-in, External, and deployment-gated Direct Development routing modes
- OpenAI-compatible external gateway with API key, OAuth 2.0 client
  credentials, MuleSoft Client ID Enforcement request headers, custom CA, and
  optional mTLS
- encrypted secrets using the stable `APP_DATA_ENCRYPTION_KEY` contract
- stable gateway model IDs/aliases with tool and Vision capability metadata
- System Administrator Portal/API configuration, saved-route connection test,
  redacted responses, and metadata-only lifecycle audit
- fail-closed effective profile registry: External mode exposes only gateway
  profiles, remaps `system` to the gateway default, blocks direct managed-model
  tests, rejects Azure agentic retrieval whose internal LLM cannot traverse the
  gateway, and never falls back to a direct provider
- Legacy and Vision Chat/Ask now honor the same request-local effective client
  even for the reserved `system` profile
- startup loads the persisted route before building clients; test-only
  `SKIP_MANAGED_LLM_PROVIDER_LOAD` uses the Built-in default without requiring
  MongoDB
- replaced clients receive a grace period before close so in-flight requests
  can finish after an administrative route change

Reference: `docs/byo-ai-gateway.md`. P1.2 vendor conformance/templates (starting
with MuleSoft), P1.3 GPUStack/vLLM packaging, P1.4 usage reconciliation, and the
post-gateway security scan remain backlog.

Validation:

- focused gateway/provider/model/Vision regression: `38 passed`
- Python compile and focused Ruff checks: passed
- TypeScript `npx tsc --noEmit`: passed
- frontend production build: passed (existing vendor chunk-size warning only)
- portable Compose schema validation: passed
- broad service-free run: `1045 passed`, `1 deselected`, `76 failed`; failures
  are pre-existing stale snapshots expecting no `storageUrl`, paused Knowledge
  metadata field-count expectations, and related file-strategy snapshots. None
  involve the gateway/runtime files. `tests/test_app_config.py` remains excluded
  because its startup variants wait on an unavailable real MongoDB service.

The follow-up MuleSoft authentication adapter adds the explicit
`mulesoft_client_id_enforcement` profile. It sends `client_id`,
`client_secret`, and `ClientId` exactly at the OpenAI-compatible gateway
request, removes the SDK Bearer placeholder, encrypts the Client Secret, and
keeps it redacted from administration responses. Focused gateway validation is
`15 passed`; Ruff, Python compilation, TypeScript compilation, the memory-safe
production build, rebuilt local Compose runtime, and live/ready health checks
pass. A real customer gateway test remains manual because credentials are not
stored in the repository.

## 2026-11-21: P1.2 Gateway conformance and MuleSoft profile

P1.2 adds a persisted Generic OpenAI-compatible/MuleSoft gateway template and
an administrator-run conformance report for the saved default route. The
bounded probes require Gateway authentication, Chat Completions and streaming;
Tool calling and Vision become required only when the model declares those
capabilities. Reports contain pass/fail/skipped, a safe error category, HTTP
status and allowlisted correlation IDs. They never include upstream response
bodies, prompts, completions, credential headers or secrets. The lightweight
Test route now returns the same bounded diagnostics rather than a generic
failure message.

Focused Gateway validation passes `20` tests. Python compilation, focused Ruff,
TypeScript compilation, the memory-safe production build and rebuilt local
Compose runtime pass. Live conformance initially reported a safe HTTP 401
diagnostic. After the downstream MuleSoft/Azure OpenAI configuration was
corrected, the product owner confirmed that authentication, Chat Completion,
streaming and Tool Calling all pass and the report is **Ready**. Vision remains
correctly skipped because it is optional for the declared route.

## 2026-11-21: P1.3a Private model control-plane packaging

The optional `docker-compose.private-llm.yml` overlay pins GPUStack `v2.3.1`,
persists its control-plane state, binds its administration UI to loopback and
adds a metadata-free GPUStack `/healthz` check to System Health. GPUStack API
keys and worker tokens are deliberately absent from Compose and System Health;
the dedicated inference key remains encrypted in the existing Enterprise AI
Gateway settings. GPU workers remain separate Linux GPU hosts, and GPUStack
deploys/manages vLLM rather than embedding an inference runtime in the
InsightSphere application container.

`docs/private-model-control-plane.md` defines the supported architecture,
worker prerequisites, model/capacity sizing inputs, Gateway connection,
side-by-side rollout and alias rollback, backup/recovery and production
acceptance. Governed inventory/capacity visibility and rollout automation are
implemented in the P1.3b slice recorded below.

P1.3a focused Gateway/System Health/Compose regression passes (`41 passed`).
Ruff, Python compilation, TypeScript compilation, the memory-safe production
frontend build, merged Compose schema and production application image build
pass. The broader service-free run reaches `1056 passed`; its `77` failures are
the pre-existing stale `storageUrl`, paused metadata-profile/search-field and
workspace PDF fixture expectations, not P1.3a runtime failures. Real GPU worker,
vLLM model and failover acceptance require an NVIDIA-enabled test host.

## 2026-11-21: P1.2.1 MuleSoft Semantic Routing

The Enterprise AI Gateway now distinguishes Model-Based and MuleSoft Semantic
routes. Each saved route has a stable InsightSphere Route ID, routing strategy,
capability flags and an optional proxy-specific Base URL. Model-Based requests
continue to send the configured upstream model alias. Semantic Chat
Completions retain the same OpenAI-compatible SDK and authentication path, but
the governed HTTP transport removes the `model` property before transmission
so the MuleSoft Semantic Model Proxy can select a model from request content.
No prompt or response is persisted by this adapter.

The administration UI can configure both proxy types side by side and select
which saved route to validate. Conformance adds a required Semantic Routing
check for semantic routes and safely displays the upstream-selected model when
the response provides one. Existing saved routes migrate logically to
`model_based`, and the API serializes explicit routing defaults for older
records. Credentials, CA and mTLS settings remain gateway-wide; separate
MuleSoft proxy paths are supported when they use the same client application.
Live Semantic Proxy acceptance remains pending.

Validation: focused Gateway regression passes (`24 passed`); focused Ruff,
Python compilation, TypeScript compilation, production frontend build and
portable Compose schema validation pass. The service-free suite reaches `1060
passed`, `1 deselected`, `76 failed`; the failures are the same pre-existing
legacy `storageUrl`, paused Knowledge metadata/search-field and related fixture
expectations recorded for the preceding Gateway slices, not Semantic Routing
failures.

## 2026-11-21: P1.2.2 AI Runtime information architecture and Model Proxies

System Administration now presents **AI Runtime & Models** as Routing Overview,
Built-in Providers, Enterprise Gateways and Private LLM Infrastructure instead
of stacking unrelated configuration forms. The Overview identifies the active
runtime policy and keeps inactive Built-in records visible for controlled
rollback without implying that External mode can bypass the Gateway.

The MuleSoft UI and API now model Gateway -> Model Proxies. A shared Gateway
Base URL combines with each validated relative Proxy Path, while an advanced
full-URL override supports a proxy on another origin and preserves legacy
records. Each proxy declares Model-Based or Semantic routing, capabilities and
an internal stable ID. Test and Conformance actions are available on each saved
proxy card rather than through one global route selector. Existing `models` and
`default_model_id` records remain compatible; the API adds `proxies` and
`default_proxy_id`, and Agent profile IDs remain unchanged.

Validation: focused Gateway regression passes (`28 passed`); focused Ruff,
Python compilation, TypeScript compilation, the memory-safe production build,
portable Compose validation and rebuilt local `app`/`line-bridge` health checks
pass. The service-free suite reaches `1064 passed`, `1 deselected`, `76 failed`;
all failures are the previously recorded legacy snapshot, paused Knowledge
metadata/search-field and related fixture expectations, not AI Runtime or Model
Proxy regressions.

## 2026-11-21: Semantic topic-aware conformance probe

Semantic Proxy Test and Conformance no longer reuse the generic Model-Based
`Reply with OK` health prompt, which can legitimately miss every MuleSoft
semantic topic and return `route_or_model_not_found`. Each Semantic Proxy card
now requires an operator-entered probe that matches a configured topic. The
value remains ephemeral browser/backend request data: it is not added to the
persisted Gateway document, response payload, application log or lifecycle
audit metadata. Chat, streaming, Tool Calling and Vision checks retain the same
topic context, while Model-Based proxies keep the bounded default probe.

## 2026-11-21: P1.3b governed private-model inventory and rollout

The **Private LLM Infrastructure** tab now configures a separate encrypted
GPUStack management credential and reads the official GPUStack v2.3.1
`/v2/workers`, `/v2/models`, and `/v2/model-instances` APIs. Inventory is
paginated and normalized to operational capacity only: worker readiness,
CPU/RAM, GPU names/utilization, total/used/allocated/available VRAM, model
replicas, and instance placement. Worker IPs, device UUIDs, model paths,
environment variables, API keys, prompts, and responses are omitted from API
responses and lifecycle audit metadata.

Model-Based Enterprise Gateway proxies support an approval-gated rollout plan.
Preflight requires a Running candidate, the configured ready-replica count and
Running instances across the configured number of distinct workers. Activation
rechecks capacity, runs full Gateway Conformance against an in-memory candidate
route, rejects stale plans, and changes only the selected proxy after explicit
System Admin confirmation. The persisted plan records the exact prior model;
Rollback validates that route and restores it without editing Agent records.
Semantic proxies remain gateway-managed and are deliberately ineligible for a
model-ID rollout.

Focused P1.3b/Gateway/Compose validation passes (`39 passed`). Ruff and Python
compilation pass, and the memory-safe TypeScript/production frontend build
passes. The wider service-free run excluding the environment-blocked
`tests/test_app.py` and `tests/test_app_config.py` reaches `1026 passed`,
`1 deselected`, `7 failed`; those seven are the already-recorded stale
`businessMetadata` ingestion/search-field expectations and are unrelated to
P1.3b. Real multi-worker acceptance still requires at least two GPUStack
workers and a deployed vLLM candidate; the production acceptance sequence is
documented in `docs/private-model-control-plane.md`.

## 2026-11-21: deployment-mode launcher for private AI infrastructure

The root `./nexora` launcher now keeps the Compose file set consistent across
start, infrastructure-only start, recreate, logs, status, validation and stop
operations. Its ignored `.env.nexora-runtime` selection supports `local-simple`,
`private-enterprise`, and `external-gateway`, plus optional TLS, OCR and an
operator-owned Datadog overlay. Secrets remain in the separately protected env
file and the launcher never renders them during preflight.

`private-enterprise` and `external-gateway` apply
`docker-compose.external-ai-runtime.yml`, which puts bundled Ollama services
behind an inactive profile. Private Enterprise then adds the pinned GPUStack
overlay. `./nexora infra up` starts only data/integration infrastructure and
the mode-appropriate model control plane; it never starts the Portal/API. This
allows GPUStack workers and vLLM chat/embedding routes to become Ready before
the complete InsightSphere stack starts. The original direct base Compose
command retains Ollama for backward compatibility. Mode changes remove stale
containers with Compose orphan cleanup but never remove named data volumes.

The Dev Container isolates Docker CLI state through
`DOCKER_CONFIG=/home/vscode/.docker-nexora`. This prevents stale VS Code
`dev-containers-*` credential helpers from blocking public image pulls.
Private-registry login remains an explicit local operator action and no Docker
credential file is stored in Git.

Private LLM inventory now distinguishes GPUStack's physical VRAM telemetry
from scheduler capacity. The API and Portal expose physical used/free,
model-allocated, system-reserved and schedulable VRAM separately, retain the
legacy bounded available field for compatibility, show GPU compute utilization,
and timestamp each inventory snapshot. This avoids comparing GPUStack's live
VRAM utilization percentage with InsightSphere's post-allocation capacity as
if they were the same metric.

## 2026-11-21: provider-page UI polish and gateway profile labels

The Built-in Providers header now uses a compact responsive **Add Provider**
button. It remains aligned with the section title on desktop and moves below
the description on narrow screens without stretching across the page.

Enterprise Gateway runtime profile labels now distinguish the default route
from an explicitly pinned Model-Based proxy and from a Semantic proxy. Profile
IDs and routing behavior are unchanged, so existing Agent assignments remain
compatible. Focused Gateway tests pass (`36 passed` together with the private
control-plane tests), Ruff and diff checks pass, and the memory-safe production
frontend build passes.

Model Proxy configuration now uses compact single-open accordions instead of
rendering every proxy form at full height. The collapsed summary retains the
proxy name, routing strategy, default assignment, resolved endpoint, unsaved
state and latest conformance readiness. Adding a proxy opens only the new form;
removing one keeps the remaining accordion indexes consistent. This is a UI-only
change and does not alter persisted Gateway documents or runtime routing.

## 2026-11-22: governed route and LangGraph token analytics

LangGraph now carries the OpenAI-compatible completion `usage` returned by each
model iteration into the existing durable usage event. The persisted record
contains only bounded model/provider/routing dimensions and token counts; prompt
and response content remain excluded. Requests are also classified as
`built_in`, `external_gateway`, or `direct_development` from the effective
server-side route rather than from user input.

Usage Analytics adds an **LLM route** filter and breakdown with operator-facing
labels. Historical rows without the new dimension remain visible as
**Unknown / legacy** instead of being guessed or rewritten. Focused runtime,
metering, analytics, and Gateway validation passes (`55 passed`), Ruff and diff
checks pass, and the memory-safe TypeScript/production frontend build passes.

## 2026-11-22: persistent Portal dialogs and analytics refresh

Usage Analytics now has an explicit manual Refresh action, an opt-in 30-second
Auto refresh action, and a visible Close action. Closing the dialog cancels its
refresh timer; reopening still performs the normal immediate load.

The Portal also installs one Material UI Dialog-specific backdrop guard. A
click outside a Dialog no longer discards a form or long-running view. Existing
explicit Close, Cancel, Save and other intentional actions retain their normal
behavior, and Escape-key behavior remains owned by each individual Dialog.
The guard handles both the Backdrop element and Material UI's Dialog container
click path, and is deliberately scoped to `.MuiDialog-root`; Menu, Select,
Popover and other ordinary transient backdrops are unchanged. File Management
also rejects `backdropClick` locally as defense in depth. File Management,
Personal File Management and Approved Web Sources use the same explicit,
labelled Close action with a Close icon rather than an icon-only X.

The audit covered all 75 Material UI Dialog instances and found an explicit
Close, Cancel or other intentional closing action in each Dialog body.
TypeScript compilation, the memory-safe production frontend build, the rebuilt
local application image, and live/readiness health checks pass.

## 2026-11-22: GPUStack console access and SSO-ready link

Private LLM Infrastructure now stores a browser-facing GPUStack Console URL
separately from the internal management API URL. The System-Admin-only Open
GPUStack Console action opens a new tab without referrer/opener access and never
places an API key, password or InsightSphere session token in the URL. Console
URLs accept credential-free HTTPS or HTTP only for loopback/private/internal
hosts.

Console sign-in is explicitly declared as Local, OIDC SSO or SAML SSO. Local is
the backward-compatible default. Selecting an SSO mode does not bypass
GPUStack authentication or copy IdP credentials from InsightSphere; GPUStack
must be configured independently with its own OIDC client or SAML service
provider. This preserves a clean move from local administration to shared-IdP
SSO without changing Agent model routing.

Focused private-control-plane and Gateway validation passes (`37 passed`),
focused Ruff and diff checks pass, and the memory-safe TypeScript/production
frontend build passes.

## 2026-11-22: Insights navigation consolidation

Usage Analytics/My Usage and Feedback Dashboard no longer occupy a separate
Chat-sidebar section. They are grouped under **Insights** inside Admin
Management, ordered immediately after **System administration** in the
system-wide workspace. The Team workspace also exposes Insights after its
governance group. Selecting an Insights entry opens the existing governed
dashboard directly; closing it returns to Admin Management, where an explicit
reopen action remains available.

Existing analytics and feedback permission checks are retained. The Admin
Management launcher also recognizes dashboard-view permissions so a delegated
viewer does not lose access merely because they lack unrelated management
permissions. The memory-safe TypeScript/production frontend build passes.

## 2026-11-22: Agent and knowledge selector usability

The Chat and Ask Agent selectors now show only the operator-facing Agent name;
internal managed profile identifiers, model routing details, temperature and
token limits are no longer rendered in the selection UI. Hovering an Agent
shows its configured task/role description. The selected-Agent summary follows
the same rule and no longer exposes the internal model profile label.

Knowledge scope keeps the existing backend `global` contract but labels it
**Company**, with Company and Personal presented side by side. Data Groups add
a selected count, **Select All**, **Clear**, search and explicit empty states.
Per-group access descriptions are omitted from this compact selector; access
enforcement is unchanged. Retrieval ACL behavior and persisted Agent UI
preferences are unchanged. The memory-safe TypeScript/production frontend
build passes.

File Management presents **Team Files Management** before the organization-wide
tab and labels the existing backend `global` scope as **Company Files
Management**. Permission checks and stored scope identifiers are unchanged.

## 2026-11-22: Agent authoring form usability

Agent Create, Edit and View now group Temperature, Seed, token and Knowledge
retrieval limits in a compact responsive **Model behavior** panel. All five
Prompt sections are multiline fields that preserve line breaks and provide an
explicit Expand action for longer authoring or review in a large editor. The
stored Agent configuration and Prompt contracts are unchanged. Frontend
TypeScript validation, focused diff checks and the memory-safe production build
pass; the existing large vendor-chunk warning remains.

## 2026-11-22: Draft Agent Playground — Phase 1

Create/Resume Agent Setup now opens as a full-screen responsive authoring
workspace. Desktop keeps compact accordion-based Agent configuration beside a
sticky Playground; smaller screens use the same Playground as a dedicated tab.
Every run saves the private draft first, uses only the signed-in manager's
authorized Company/Personal/Data Group scope, and returns the answer, citations
and bounded diagnostics for runtime, route, model, latency, token counts, tool
status and run ID. Test conversations remain request-local and are not written
to ordinary Chat History.

`POST /teams/<team_id>/agents/<agent_id>/playground` requires Team **Manage
agents**, exact Team ownership and an unexpired private draft. It loads Prompt,
model and tool bindings only from the server-side draft; active Agents and a
client request for live mode fail closed. Normal Chat, sub-agent and Agent API
draft rejection remains unchanged. Playground usage is metered separately as
`request_mode=playground` while reserving against Chat quota rules, and Agent
Audit records identify `execution_context=playground` without storing prompt,
response or tool output.

Safe mode is enforced inside the LangGraph Tool Registry using server-selected
allowed risk levels. RAG, read-only database/Web/REST/mail/document/MCP tools
and chart rendering may execute; write, externally ambiguous and delegation
tools return policy-denied results without invoking their handlers. Adapter
risk metadata now distinguishes REST GET from non-GET, read versus create
Business Documents, mail read versus send, and read-only versus write-capable
MCP tools. Legacy Playground intentionally tests Prompt, model and authorized
Knowledge only because its older confirmation-based external API flow does not
use the centralized Tool Registry.

Focused Agent runtime, draft authorization, effective access, MCP, Business
Documents, usage metering and analytics validation passes (`108 passed`).
Python compilation, undefined-name Ruff checks, TypeScript compilation and the
memory-safe production frontend build pass. The full repository Ruff run still
reports its pre-existing legacy formatting and lint debt; no broad formatter
was applied. Live provider/Knowledge and browser-level responsive acceptance
remain manual.

The broader service-free Python run completed with `1088 passed`, `76 failed`
and `1 deselected`. The failures are existing stale snapshot/schema
expectations: Ask/Chat snapshots do not include the newer `storageUrl` field,
and ingestion/search-manager tests do not include the newer processing and
business-metadata fields. None of the failures exercise the Playground route
or safe Tool Registry policy; the focused Playground-related suites above
remain green. The stale baselines were not rewritten as part of this slice.

## 2026-11-22: Enterprise Gateway embedding profiles

Knowledge indexing and retrieval continue to use the single system-wide Active
Embedding Profile; Agent LLM selection never changes the vector space. Managed
Embedding Profiles now support an **Enterprise AI Gateway** provider that stores
only the embedding model alias, proxy path, dimensions, and Qdrant collection.
Runtime and connection tests reuse the active External Gateway base URL,
authentication, TLS, and timeout policy without copying its credential into the
embedding profile. Gateway-backed profiles fail closed when External Gateway
mode is not active, and activation retains the existing restart and full
re-index requirements.

Focused Embedding Profile, Enterprise Gateway, and Playground authorization
validation passes (`73 passed`). Python compilation, undefined-name Ruff,
TypeScript compilation, and focused diff checks pass. A real embedding proxy
path/model/dimensions are still required from the Gateway operator before the
current environment profile can be replaced and live Knowledge retrieval can
be accepted.

## 2026-11-22: controlled embedding migration workflows

Embedding Profiles now separate two previously missing operator workflows.
**Start full re-index** inventories stored Personal, Team, Company, and approved
web sources, requires a typed profile-specific confirmation, creates a durable
run plus per-source items, and reuses the existing ingestion pipeline so source
ACLs, business metadata, processing manifests, and deterministic index IDs are
retained. The Portal polls queued/running/succeeded/failed progress. The backend
now rejects **Mark re-index complete** until the latest run completed with every
item successful.

For endpoint-only moves, an active/running managed profile exposes **Adopt
existing collection** instead of unlocking general edits. The server samples
stored text vectors, generates fresh vectors with the running profile, validates
dimensions and a minimum cosine threshold, repeats the test during the confirmed
write, updates only the collection binding, records bounded evidence, and marks
restart required while clearing the full re-index requirement. Other managed
profiles cannot share the adopted collection; the read-only environment
collection can be adopted through this explicit compatibility gate.

Focused Embedding Profile, Gateway, Playground authorization, and ingestion-job
validation passes (`88 passed`). Python compilation, undefined-name Ruff,
TypeScript compilation, focused diff checks, the production frontend build,
manual-DOCX validation, and the rebuilt local application image pass. The live
container reports healthy with live/readiness HTTP 200, and the durable run/item
collections contain their expected indexes. Destructive full re-index execution
was deliberately not started during acceptance; the current operator can choose
the confirmed full re-index or the compatible-collection adoption path in the
Portal.

## 2026-11-22: Playground execution trace

Draft Agent Playground now has **Chat** and **Trace** views. LangGraph emits an
ordered execution trace from the runtime itself: model iterations are
interleaved with Knowledge, Tool, MCP, Integration, and Sub-agent execution.
The route surrounds those runtime events with input/output guardrail and answer
delivery steps. Each step is bounded to allowlisted metadata: status, duration,
iteration, model, source, risk level, argument-key names, requested tool names,
and token counts. It never returns hidden model reasoning, raw Prompt content,
argument values, tool output, or credentials. Legacy runs explicitly show their
coarser Prompt/RAG boundary.

The Trace view includes a safe configuration snapshot (Prompt revision hash,
model route, Temperature, token limit, Knowledge mode, and selected-scope
count). Blocked/tool-error runs open Trace automatically. If the selected LLM
or external gateway fails before returning an answer, the error response now
includes the completed safe steps plus failure stage, exception type, route,
and run ID; the frontend retains that diagnostic response and opens Trace.

Focused Agent runtime and management-security validation passes (`49 passed`).
Python compilation and the memory-safe TypeScript/production build pass. Live
provider execution and browser-level responsive acceptance remain manual.
The broader service-free run was stopped after `186 passed`, `69 failed`, and
`1 deselected` because a legacy fixture attempted an unavailable MongoDB
connection during application startup. All 69 observed failures were the
already-recorded Ask/Chat `storageUrl` snapshot mismatch; no Trace-focused test
failed before the stop.

## 2026-11-22: Active Agent private revisions

Editing an active Agent now creates or resumes a separate private revision.
The revision clones Prompt, configuration, and all six native binding families
(REST, database, mail, business documents, messaging, and chart), is hidden
from the main Agent list, and remains unavailable to Chat, Agent API, Catalog,
and delegation. Its Playground uses the real draft configuration and cloned
bindings. Discard deletes only the revision; deleting an active Agent also
removes any child revisions.

**Publish changes** retains the stable active Agent ID used by Chat, API keys,
Catalog, and sub-agent references. The backend verifies the active Agent has
not changed since revision creation, acquires a publish lock, promotes the six
binding families, updates Prompt/configuration, and rolls all binding families
back if the final Agent update fails. New requests fail closed briefly while
the publish lock is present. Direct edits to active Agent documents are now
rejected; callers must use the revision workflow.

Focused revision lifecycle, Agent management security, and runtime validation
passes (`58 passed`). TypeScript and the memory-safe production build pass.
The product owner manually accepted the Active Agent private-revision workflow,
Playground execution Trace, Prompt/Integration publish, revision discard, and
External Gateway failure diagnostics on 2026-11-22. This slice is complete and
must not remain listed as pending acceptance.
The next Playground phases—automated evaluations, Active-versus-revision
comparison, attachments, approval-gated testing for non-mail write tools, and
cross-revision Trace export/comparison—remain in the unscheduled product
backlog. The product owner pulled the narrowly governed Mail Send test into the
implemented scope on 2026-11-25; do not infer approval for other write tools.
The full external Customer Portal—branded Chat, customer/guest identity,
Internal/External information separation, rate-limit/abuse analytics,
feedback/human escalation, and read-only SAP Business One integration—was also
moved to the unscheduled backlog. The already-implemented External Customer
API/channel foundation remains in place; do not infer authorization to build
the Portal from that foundation.
The live Datadog demo—Agent overlay installation, logs/metrics/traces export,
dashboards, monitors, telemetry-content inspection, and an end-to-end
Agent/LLM/RAG/Tool/MCP trace—was moved to the unscheduled backlog. The existing
provider-neutral OpenTelemetry, JSON logging, health, and content-free span
foundation remains implemented. Do not install Datadog or add a mandatory
vendor dependency without a new product-owner decision.

## 2026-11-22: Chat History sidebar alignment

The Chat sidebar History list now follows the primary navigation typography
and spacing: 14px medium-weight titles, aligned left padding, compact date
groups, and a consistent hover action area. The duplicate nested History
heading was removed. Conversation titles retain their full value and use CSS
ellipsis plus the existing tooltip instead of being cut at a fixed character
count, which also improves Thai and responsive rendering.

The memory-safe TypeScript/production build passes. The rebuilt application
container is healthy and both live/readiness endpoints return HTTP 200.

## 2026-11-22: Native Private AI Infrastructure lifecycle

The System-Admin private-model surface is now branded as **Private AI
Infrastructure**, with a small **Powered by GPUStack** attribution. Connection
and advanced-console settings are collapsed behind a secondary action, while
capacity refresh and governed model deployment are first-class InsightSphere
actions. The guided deployment accepts only a route name, Hugging Face
repository, LLM/Embedding category, and replica count and pins the backend to
vLLM with spread placement; it cannot forward arbitrary environment values,
commands, images, backend arguments, or credentials.

Existing models can be scaled, stopped through scale-to-zero, and restarted
from the native Models table. Each mutation has a confirmation dialog and an
exact backend confirmation token, remains System-Admin-only, runs through the
encrypted server-side GPUStack management credential, and emits an integration
lifecycle audit event. Manual scale/stop rejects a model owned by an enabled
GPUStack scaling schedule. Advanced GPUStack capability remains available via
the separately authenticated Advanced console.

The management contract was checked against the pinned GPUStack v2.3.1 source:
`POST /v2/models`, `PUT /v2/models/{id}`, and
`POST /v2/models/{id}/restart`. Focused control-plane, Compose, and System
Health validation passes (`30 passed`); focused Ruff/undefined-name checks and
the memory-safe TypeScript/production build pass. The rebuilt local application
is healthy and its live/readiness endpoints return HTTP 200. Live multi-GPU deployment
acceptance still requires a configured GPUStack control plane and worker. The
broader service-free run was stopped after `189 passed`, `69 failed`, and `1
deselected` when it entered the known slow legacy app-startup path. All 69
failures were the pre-existing Ask/Chat snapshot mismatch (principally the
additional `storageUrl: null` field); no Private AI Infrastructure test failed.
The product owner manually accepted native model Start (scale from zero) and
Stop (scale to zero) against the configured GPUStack environment on 2026-11-22.
These lifecycle actions are complete and are no longer awaiting acceptance;
live Deploy and Restart acceptance remain separate operator checks.
The Deploy dialog now includes a small test preset verified against the pinned
GPUStack v2.3.1 vLLM test surface (`Qwen/Qwen3-0.6B`, one replica), plain-language
field guidance, duplicate-name/format validation, and a review summary before
confirmation. The preset only fills the form; it never starts a download or
allocates GPU capacity without the operator selecting Confirm deployment.
The first live Deploy acceptance exposed a real GPUStack v2.3.1 database
constraint: `models.cluster_id` is non-null, while the original guided request
did not select a cluster. GPUStack received `POST /v2/models`, failed its model
insert with `IntegrityError`, and returned HTTP 500; this was not an API-key or
GPU-capacity failure, and the transaction created no model. Inventory now also
reads the bounded `/v2/clusters` view, the form selects a Ready cluster (the
current environment reports `IS_LocalAI`), and `cluster_id` is required by both
frontend and backend validation. Mutation errors now report a safe HTTP-status
diagnostic rather than the former undifferentiated rejection message. Live
Deploy acceptance must be retried after this correction.
The corrected live deployment was accepted on 2026-11-22: model id `14`
(`qwen3-0.6b-demo`) was created on cluster `IS_LocalAI`, scheduled through
vLLM, reached Running with its GPUStack route Active, and was subsequently
scaled and stopped successfully through the native lifecycle actions. It is
currently intentionally stopped at zero replicas. Live Deploy, Start, and Stop
are accepted; Restart remains a separate acceptance check.

Running LLM rows now expose a native **Test** action. The System-Admin-only
backend resolves the model by its bounded inventory ID, requires Running with
at least one Ready replica and the `llm` category, then calls GPUStack's pinned
`POST /v1/chat/completions` contract through the encrypted server-side key.
It does not modify or use the active MuleSoft Gateway. Test prompts are bounded
to 4,000 characters and neither prompt nor output is written to lifecycle
audit/log metadata; the browser receives only bounded answer text, finish
reason, latency, and token counts. The product owner manually accepted live
native inference Test against the configured GPUStack environment on
2026-11-22.

Guided deployment now reads GPUStack's pinned v2.3.1 model catalog instead of
requiring the operator to know a repository ID. The searchable selector is
filtered by LLM/Embedding workload, loads cluster-specific Hugging Face/vLLM
variants, shows bounded size/capability/license/backend/quantization metadata,
and fills the stable route name and repository. **Custom model** remains an
explicit fallback rather than pretending the curated catalog contains every
Hugging Face model.

The form now requires a GPUStack model-evaluation preflight before Confirm is
enabled. It shows bounded estimated RAM/VRAM and compatibility/scheduling
messages; any field change invalidates the result. The backend repeats the
same evaluation immediately before `POST /v2/models`, preventing a caller from
bypassing the browser gate. Catalog/evaluation responses are allowlisted and
do not forward environment values, credentials, prompts, or internal model
metadata. Focused control-plane, Compose, and System Health validation passes
(`34 passed`), focused diff checks and Python compilation pass, and the
memory-safe TypeScript/production build passes. Live Catalog selection and
resource-fit display remain the operator acceptance check for this slice. A
read-only live control-plane check resolved `Qwen3-0.6B` from the catalog and
its single Hugging Face/vLLM variant for `IS_LocalAI`. GPUStack correctly
reported the requested additional replica as incompatible: the model needs
approximately 3.68 GiB VRAM (4.09 GiB total at the configured utilization),
while the currently available GPU had only 1.6 GiB allocatable because existing
workload capacity was in use. No model was created or changed by this check.

## 2026-11-24: Branded GPUStack advanced console

Private Enterprise now applies `docker-compose.gpustack-branding.yml` by
default. The overlay builds `nexoraai-gpustack:v2.3.1-insightsphere` from the
official `gpustack/gpustack:v2.3.1` image and a checksum-pinned GPUStack UI
v2.3.1 source archive. The source patch is deliberately limited to the
InsightSphere title/assets, navigation theme, **Back to InsightSphere** tab
action, and visible **Powered by GPUStack** attribution; GPUStack business and
authentication behavior remain upstream. The Apache-2.0 UI license is copied
into the derived image.

The runtime setting `GPUSTACK_BRANDING=enabled|disabled` is fail-closed and is
enabled by default. Setting it to `disabled` removes only the branding overlay,
so `./nexora recreate gpustack` returns to the official `GPUSTACK_IMAGE` while
retaining the existing GPUStack data volume. `infra up` now includes `--build`
so a clean Private Enterprise host can produce the derived image. The UI build
is bounded to a 1.5 GiB Node heap but reached about 1.95 GiB RSS on the current
host; use a prebuilt image or temporarily stop only GPUStack when upgrading on
a memory-constrained machine.

The derived image built successfully and the recreated GPUStack service became
healthy. `/healthz` returned `ok`; the served document title is
`InsightSphere Private AI Infrastructure`; the built assets contain the return
action and branded footer CSS; and the running container retains the original
`nexoraai_nexora_gpustack_data:/var/lib/gpustack` volume. A live read-only call
through InsightSphere's existing encrypted management credential recovered the
persisted inventory: one cluster, one worker with two GPUs, and the existing
`qwen3-0.6b-demo` and `bge-m3` models. At validation time the worker was
`not_ready` and both models were `pending` because GPUStack could not reach the
worker health endpoint at `192.168.1.102:10150`; this is an external worker
connectivity state, not a branding migration or lost data.

The **Advanced console** action is a visible top-level action beside
**Connection** on the Private AI Infrastructure card. Its former placement
inside the collapsed Connection settings made the escape hatch undiscoverable;
that duplicate was removed. The action remains disabled until a Console URL is
saved and still opens a separate tab without opener/referrer access.

Focused branding/runtime tests pass (`13 passed`), and the launcher dry run
resolves the branded overlay and `--build` successfully. InsightSphere
TypeScript checking and its memory-safe production build pass. The standard
service-free run excluding the two environment-blocked app suites reaches
`1086 passed`, `1 deselected`, and the same `7 failed` stale
`businessMetadata`/search-field expectations already recorded before this
slice; none exercises the branding overlay. Operator visual acceptance of the
login and authenticated navigation was completed by the product owner on
2026-11-24: the branded Advanced console opened successfully and its menus were
usable.

## 2026-11-25: Personal mail accounts through Team Mail Profiles

The mail integration now separates Team policy from User-owned mailbox
credentials. A Team Admin creates either a backward-compatible **Shared
mailbox** profile or a **Personal accounts** profile and binds that profile to
an Agent. Each Team member can connect, test, and disconnect their own Personal
account from **My email accounts**. At Agent runtime, the profile resolves only
the verified account belonging to the authenticated application User and the
Agent's Team. Missing, disabled, untested, cross-Team, external-channel, or
background-without-User contexts receive no Personal mail tools and never fall
back to a shared or another User's mailbox.

Microsoft 365 Personal profiles use the Team's Graph application identity and
derive the mailbox from the managed User identity; Exchange Application RBAC
must restrict the app to approved mailboxes. Gmail stores the OAuth client at
Team level and a refresh token per User. Generic mail stores Team endpoints and
the username/password per User. All secrets use the existing Fernet helpers,
remain absent from API responses, and are cleared on disconnect or profile
deletion. Provider and account mode are immutable after creation. Connection
changes invalidate linked User verification, while name-only edits do not.
Every successful User test also records the Team profile connection revision;
runtime requires an exact revision match. This keeps the path fail-closed even
if a process stops between updating a profile and invalidating linked accounts.

Mail binding list/create/edit/toggle/delete routes now enforce the Agent Team's
**Manage agents** permission. This closes a pre-existing management
authorization gap without changing Agent tool permissions or recipient policy.

Focused mail and management authorization validation passes (`19 passed`, `35
deselected`), Python compilation passes, and the memory-safe TypeScript and
production frontend build passes. The broader service-free suite excluding the
two environment-blocked application suites reaches `1097 passed`, `1
deselected`, with the same `7 failed` stale `businessMetadata`/search-field
expectations recorded before this slice; no mail test fails. Full browser
acceptance with real provider accounts remains outstanding. The rebuilt local
application is healthy and its live/readiness endpoints return HTTP 200.
Browser-based Gmail
OAuth, delegated Microsoft User OAuth, a dedicated send draft/approval screen,
attachments, reply/forward, Gmail domain-wide delegation, and generic XOAUTH2
remain follow-up work rather than being represented as complete.

## 2026-11-25: Test/Live Mail Send in Playground

LangGraph Playground can now prove Mail Send without opening non-mail write
tools. Mail **Test** mode is the default: it executes normal Mail Tool argument,
template, mailbox, recipient-domain, and maximum-recipient validation, then
returns a metadata-only simulated result before the provider call. Mail
**Live** mode uses the same provider path as a normal Agent and permits repeated
Mail Tool calls and To, CC, or BCC recipients within the Agent Mail Binding
policy. The UI keeps an orange Live status and warning visible; it does not add
a per-Run confirmation or require a recipient in advance.

The server independently validates Team **Manage agents**, draft ownership,
LangGraph runtime, the requested mail mode, source prefix, Agent Mail Binding
policy, allowed recipient domains, and the signed-in User's verified Personal
Mail account. REST, messaging, business-document, MCP, delegation, and every
other write source remain blocked in both modes. Trace and audit record the
selected mode and whether provider side effects were enabled without storing
addresses, message content, Prompt, credentials, or tool output.

Playground also treats the Mail Tool result as authoritative. If a Mail Send
fails, its response is replaced with **Email was not sent** even when the model
incorrectly claims success. Trace adds a metadata-only **Mail Send failed** step
and maps known recipient-domain/count/template failures to a safe reason without
including recipient addresses. This prevents a model-generated false success
from being presented as delivery evidence.

Focused Playground/runtime/mail/security validation passes (`76 passed`),
focused Ruff, Python compilation, TypeScript checking, and the memory-safe
production build pass. Live browser/provider acceptance remains to be completed
for this mode revision. The local app image was rebuilt after temporarily
stopping GPUStack to free build memory; both containers were restored healthy
and the app live/readiness endpoints return HTTP 200. A broader service-free
run was stopped at 17% after
`69` existing `tests/test_app.py` snapshots failed because current responses
contain the previously introduced `storageUrl` field; later fixtures also tried
to reach a live MongoDB during app startup. These failures are outside this
slice, while no focused Playground, runtime, mail, or authorization test fails.

## 2026-11-29: Audio profiles and Phase 1 Agent audio

Work is in progress on branch `feature/audio-profiles`. System administrators
can manage encrypted OpenAI-compatible Audio Profiles for speech-to-text and
text-to-speech, including a single Default profile and optional USD prices per
transcription minute and per one million speech characters. The provider
boundary accepts external gateways or local speech servers and does not depend
on the LLM provider implementation, leaving the planned LiteLLM migration open.

Authenticated Chat and Agent Playground inputs show record and audio-upload
controls only when an eligible Default or Agent-assigned profile supports
transcription. New Agents fail closed with Audio disabled. An Agent can instead
use a specific Audio Profile, or the System default only when an eligible
Default Audio Profile exists; the selector names that concrete default rather
than presenting System as if it were a provider. Existing explicit System
assignments remain readable for compatibility. The backend enforces the
assignment instead of trusting a browser-supplied profile ID. Supported
inputs are MP3, M4A/MP4, OGG, WAV, and WebM, limited to 25 MB and checked by
declared type, extension, and file signature. Selecting a file does not start
transcription or alter the editable prompt. Submit starts STT once and stores
the encrypted transcript as a User + Conversation-scoped audio attachment.
Subsequent turns send authorized attachment IDs; the backend resolves them and
adds filename-bounded transcript context without exposing transcript content in
the browser request. Up to ten audio files can be retained and independently
selected for a turn. The backend also has
an authenticated text-to-speech endpoint, but the response playback control is
not yet exposed in the UI.

Audio routing is now a system policy with **Direct or Enterprise Gateway**,
**Enterprise Gateway required**, and **Direct only** modes. Each profile is
marked Direct or Enterprise Gateway and may identify Generic OpenAI-compatible,
MuleSoft, or LiteLLM as its adapter. Runtime checks the policy server-side and
does not automatically fall back from private models to cloud models. The
provider contract remains OpenAI-compatible, so MuleSoft can proxy the audio
API now and LiteLLM can be introduced later without changing Agent config.
Authentication supports private-network/no-auth, Bearer, custom API-key header,
and encrypted client-ID/client-secret headers. A visible **Test** action opens
a focused dialog where a System Admin selects an audio sample, sees progress,
provider/model/latency and measured/billed duration status, and the returned
transcript. Audio and transcript remain transient in this dialog. Safe usage
metadata is stored for cost and operations without content.

Direct Azure OpenAI audio deployments are supported as a separate API style.
The profile stores a validated HTTPS Resource endpoint, Deployment names, and
an explicit Azure API version. Runtime safely builds
`/openai/deployments/{deployment}/audio/{operation}` and sends `api-version` as
a controlled query parameter, matching Azure's deployment-specific curl
contract without permitting arbitrary query strings in configured URLs. Azure
profiles support the encrypted `api-key` header or an Entra Bearer token.

Agent Playground now reuses the Chat composer and attachment contracts instead
of maintaining a text-only input. Draft configuration is saved before the
Playground opens. Managers can attach validated inline images for Vision-capable
Knowledge Agents, private documents for Knowledge or Agentic Agents, and audio
for managed transcription at submit time. Document files use the existing encrypted
private object store, malware scan, extraction/polling, owner+conversation ACL,
Agent document policy, and temporary retrieval index; image limits and Vision
policy are also unchanged from Chat. Trace exposes only attachment counts, not
filenames, image data, document excerpts, or transcript content. Audio upload
remains available even when the browser cannot expose microphone recording.
Agent configuration labels the file policy **Image and document attachments**;
audio remains separate because the raw audio is transient while only its
encrypted transcript and metadata are retained as a conversation attachment.
The shared paperclip picker accepts supported image, document, and audio files;
audio is routed to managed transcription while the microphone remains a
separate action. Selecting audio for an Agent with Audio disabled returns a
clear configuration message instead of greying out audio files in the browser
picker.
The microphone records a pending audio item and does not call STT when recording
stops. While recording it changes to a red Stop control, then returns to the
microphone and shows the pending recording in the composer. The meaning is
decided at Submit: when the Chat input contains text, that text is the prompt
and the recording is persisted as conversation audio content; when the Chat
input is empty, the recording is transcribed without persistence and its exact
transcript becomes the prompt. No implicit summarize/analyze instruction is
added to microphone recordings. Tooltips describe the user action without
exposing the STT provider or model. Paperclip audio remains conversation
content, and the visible typed prompt determines what the Agent should do with
that content.
The composer keeps visible audio states: **Ready to send**, **Transcribing
audio**, or **Failed**, and persisted files expose **Using/Use** selection plus
their original filenames. Multiple audio files can be selected in one picker
operation or added later. A failed STT call keeps only the failed draft for
retry; successful transcripts remain in the conversation so downstream Agent
failures do not charge for STT again. Chat and Playground display the prompt
the user typed while the Agent receives that prompt plus the selected bounded
audio transcripts as runtime context. Chat transcript expiry follows effective
System/Team Chat History retention, is refreshed with conversation activity,
and is cascaded on conversation deletion. Policy changes recalculate existing
transcript expiry. Playground transcripts expire after 24 hours and Restart
deletes them immediately.

Audio Usage Analytics records only operation, profile/provider/model, route
type/gateway adapter, managed
User/Team/Agent identifiers, duration when reported by the provider, character
count, byte counts, latency, and a price snapshot. It never stores audio,
transcripts, prompts, responses, API keys, or provider error bodies. The Usage
Analytics UI includes an Audio tab and a content-free raw Audio CSV export.
Transcription calls whose compatible provider does not report duration remain
explicitly unpriced rather than estimating an inaccurate duration.

Focused Audio routing, profile, usage, Agent assignment, Azure deployment, and
speech regression validation passes (`34 passed`). TypeScript checking and the memory-safe
production build pass. The broader service-free regression excluding the two
environment-dependent application suites reaches `1144 passed`, `1 deselected`,
with the same `7 failed` stale `businessMetadata`/search-field expectations
recorded before this slice. Live browser acceptance against real GPUStack and
MuleSoft routes remains outstanding, as do response playback,
LINE/audio-channel handling, and audio attachments in conversation history.

The follow-up fail-closed Agent default and attachment-label refinement passes
the combined focused Audio and Chat attachment regression (`58 passed`),
TypeScript checking, and the production frontend build.

## 2026-11-30: GPUStack deployment hardening and multi-worker operations

Private AI Infrastructure now exposes governed multi-worker operations without
requiring the GPUStack console for routine diagnosis. Inventory reports worker
heartbeat age/staleness, safe diagnostics, model operational state, Ready
replicas, distinct serving workers, replica distribution, placement strategy,
and model instances stuck in a converging state. **Check readiness** performs a
fixed content-free inference call for every serving Chat or Embedding model and
returns only readiness, latency, and bounded error codes. It does not retain or
display model output. Manual replica changes preserve cluster, backend,
categories, model-route, source, and `spread` placement fields.

Embedding calls now retry transient connection, timeout, and 5xx failures up to
three times with bounded backoff, then return a safe HTTP 503 without leaking an
upstream body. The App-only deployment records GPUStack container identity,
start time, and restart count and fails if the control plane changes. Its
memory-safe flow stops Docling and the old App/Line Bridge, builds their shared
image once, and restores services without rebuilding GPUStack. Preflight uses
free swap rather than installed swap, and the GPUStack Compose service has a
lower OOM-kill score as defense in depth.

Focused control-plane, embedding, and runtime validation passes (`41 passed`),
with preflight enforcement coverage bringing the runtime subset to `14
passed`; focused Ruff and TypeScript checking pass. The first live App deploy rebuilt the frontend
and restored App, Line Bridge, and Docling healthy, but the new guard correctly
detected that the kernel had OOM-killed GPUStack's Envoy during the build and
GPUStack restarted once. A later host-side production build could not complete
because the 1 GiB swap file was already full; the control plane did not restart
again and all stopped services were restored healthy. The new OOM score takes
effect on the next intentional GPUStack recreation. Increase free
swap/RAM before the next build on this host.
`./nexora preflight` now fails with exit code 2 instead of printing a false
success when host-capacity checks fail. App live and readiness endpoints return
HTTP 200 after service restoration.

Live readiness currently reports `unavailable`: zero of one registered workers
is Ready, and both `qwen3-0.6b-demo` and `bge-m3` have no running replica. This
is an external worker condition, not an App deployment failure. Multi-worker
software support is implemented, but production acceptance remains open until
two real workers pass spread placement, worker-loss failover, recovery, and
rollback drills under representative load.

After the `RobotGG-Linux` worker was powered on, live acceptance showed a fresh
heartbeat, one Ready worker, `bge-m3` Running on its RTX 4080, no stuck
instances, and a successful Embedding inference probe in 106 ms. The stopped
`qwen3-0.6b-demo` route has zero requested replicas. Readiness now treats an
intentional zero-replica model as Skipped rather than degrading the health of
serving models; the focused control-plane suite passes (`23 passed`). This
follow-up code is validated but awaits the next capacity-safe App image build
because current free swap is zero.

## 2026-11-30: Code stabilization and Evidence Matrix export

The service-free regression baseline is clean: `1330 passed`, `1 deselected`,
and zero failures. Stale Azure Search field-count expectations now verify the
four implemented business-metadata fields by contract, legacy Ask/Chat
snapshots reflect the current generic Knowledge prompt and `storageUrl`, and
Cosmos conversation-deletion tests mock the attachment/audio cleanup boundary.
Empty business metadata is no longer projected as `businessMetadata: []` into
the search index. The frontend test artifact was restored from the deployed
production image because this host still lacks safe build headroom.

Evidence Matrix answers now retain a content-free workflow marker in response
context and history. A valid eight-column matrix exposes CSV and real XLSX
downloads with a visible requirement count. The browser exports only matrix
rows; the authenticated XLSX endpoint accepts exactly the governed columns,
limits exports to 1,000 rows and 10,000 characters per cell, removes illegal
Excel control characters, neutralizes spreadsheet formulas, and never receives
the Prompt, trace, or unrelated answer context. Invalid tables show a clear
non-exportable state. Focused regression passes (`141 passed`), focused Ruff
and TypeScript checking pass. Durable progress/retry and structured server-side
evaluation were implemented in the follow-up slice below.

After the development container was resized, live preflight passed with 15 GiB
available RAM, 2 GiB free swap, and 678 GiB free disk. `./nexora deploy app`
completed successfully using the App-only flow; the production frontend build
passed and App, Line Bridge, Docling, and GPUStack are healthy. App liveness
returns `alive`, dependency readiness returns `ready`, and the authenticated
Evidence Matrix workbook route is present in the running image (an anonymous
probe correctly returns HTTP 401). Browser acceptance of an authenticated CSV
and XLSX download remains for the product owner.

## 2026-11-30: Durable Evidence Matrix evaluation jobs

Evidence Matrix requests from Chat and Ask now run through an encrypted,
owner-scoped background job rather than relying on a single browser-held
request. Jobs expose bounded stage/percentage progress, use a five-minute lease,
recover queued or abandoned work after App restart, allow at most three
attempts, retain only safe error codes/messages, and expire after 24 hours by
default. Conversation deletion cascades to its jobs. Raw request context,
identity claims, model output, and structured results are Fernet-encrypted at
rest with the existing stable `APP_DATA_ENCRYPTION_KEY` contract.

The backend validates the exact eight-column table and supported statuses,
materializes governed rows in response context, and the frontend prefers these
structured rows for CSV/XLSX export while retaining the legacy Markdown parser
as a compatibility fallback. Chat and Ask display the current job stage and
percentage.

Validation: Evidence Matrix job/export and worker tests pass, Chat history
cascade regression passes, TypeScript checking and the memory-safe production
build pass, and the complete service-free regression is clean (`1338 passed`,
`1 deselected`). Authenticated browser acceptance remains open.

The product owner accepted the Evidence Matrix scope on 2026-11-30. Feature
development is complete at this level and only browser Acceptance Test remains.
Do not expand it automatically. Per-requirement batching, partial results,
retrying only failed requirements, and a Legal-specific workflow are optional
backlog items to resume only if the product owner requests them.

## 2026-11-30: Auditable Usage and Estimated Cost ledger

LLM usage is now persisted as a versioned model-call ledger with deterministic
call IDs, configured and actual model identity, provider/profile/route, Agent
mode, request workload, provider token totals, normalized cached/reasoning token
semantics, and metering status. Cached input remains part of input tokens and
reasoning remains part of output tokens, so neither subset is added twice.
Each new call stores its effective Price Catalog result and unit-rate snapshot;
historical estimates therefore do not silently change when a later price
version is created.

Usage Analytics separates Requests from Model calls and shows Usage coverage
independently from Pricing coverage. Filters and grouped breakdowns cover Team,
User, Agent, Knowledge/Agentic mode, Built-in/External Gateway route, Provider,
Model, and LLM profile. Team cost is deliberately labelled estimated allocation
instead of closed chargeback. Raw CSV provides the detailed ledger, Excel adds
separate management sheets plus the ledger, and PDF provides a readable summary.
Exports contain no prompt, response, transcript, tool output, or credentials.

Focused usage/pricing/route validation passes (`39 passed`), focused Ruff,
TypeScript checking, and the production frontend build pass. The earlier
service-free regression was clean (`1343 passed`, `1 deselected`). Authenticated
browser Acceptance Test remains open. MuleSoft/provider reconciliation, THB,
budgets, closed periods, markup, and shared-cost allocation remain explicit
backlog items rather than assumed financial policy.

The App-only development deployment passed preflight and health checks. App,
Line Bridge, Docling, and GPUStack are healthy; liveness reports `alive` and
dependency readiness reports `ready`. The new Excel export route is present in
the running image and correctly returns HTTP 401 without authentication.

Usage Agent breakdowns now use a stable logical Agent identity. New revision
usage stores the Active Agent ID through `logical_agent_id`; historical rows
that predate this field fall back to normalized Agent name within the same Team.
This merges Active/Private revision/Playground usage without mixing identically
named Agents from different Teams; duplicate display labels across Teams gain a
Team suffix for clarity. The Create/Edit API currently validates only
that a name is non-empty; strict Team-level unique-name enforcement is not yet a
database contract and must not be claimed as one. Focused logical-agent usage
validation passes (`35 passed`).

Usage breakdown rows now use responsive fixed grid columns and tabular numerals
for label, request count, token/cost value, and coverage status. Values no longer
shift horizontally when their digit length changes. TypeScript and the
memory-safe production build pass, and the App-only development deployment is
healthy. Browser visual acceptance remains open.

Usage Analytics now includes System Administrator-managed **Reports & alerts**.
Policies support System or Team scope, daily/weekly/monthly schedules in an
IANA timezone, scope-matched mail profiles, delivery-time recipient authorization,
PDF/Excel attachments, monthly estimated-cost thresholds, Usage/Pricing
coverage thresholds, minimum-call noise control, and cooldown. MongoDB leases
and report/alert idempotency keys prevent duplicate scheduled delivery across
App replicas. Manual **Run now** targets only the selected policy. Delivery
history stores metadata and safe error classes without prompt, response,
transcript, tool output, or credentials. Focused automation/analytics tests pass
(`37 passed`), TypeScript checking and the memory-safe production build pass.
The complete service-free regression is clean (`1354 passed`, `1 deselected`).
The App-only dev deployment is healthy, liveness is `alive`, readiness is
`ready`, and the unauthenticated automation route returns HTTP 401. Authenticated
browser and real-mail acceptance remain open.

Mail ownership is now explicit across `catalog`, `system`, and `team` scopes.
System Administrators manage first-class shared **System Mail Profiles** under
System administration for platform reports, alerts, and future System services.
System profiles cannot appear in the Integration Catalog, be assigned to a
Team, bind to an Agent, or act as a User's Personal account. Team reports accept
only a shared profile owned by that Team, while System reports accept only a
System profile. Deletion is blocked while an Agent binding or report/alert
policy still refers to the profile. Existing records without `owner_scope`
remain compatible: a non-empty Team ID derives `team`; an empty Team ID derives
`catalog`. There is no silent migration of an unassigned Catalog profile into a
System profile.

Focused mail/catalog/automation/analytics validation passes (`67 passed`),
focused Ruff, TypeScript checking, and the memory-safe production build pass.
The complete service-free regression is clean (`1366 passed`, `1 deselected`).
Authenticated browser creation, provider connection testing, and real report
delivery remain open Acceptance Tests.

The App-only development deployment passed health checks. App, Line Bridge,
Docling, and GPUStack are healthy; liveness is `alive`, readiness is `ready`,
and the unauthenticated System Mail route correctly returns HTTP 401.

## 2026-11-30: Audio duration, failure, and report accounting

Audio Profiles now have System Administrator-configurable maximum clip duration
(10–3,600 seconds, default 600) and provider timeout (10–900 seconds, default
120). The App runtime includes `ffprobe` and measures the validated temporary
file in a bounded local process before STT. A measured clip over the profile
limit is rejected before provider contact. The existing 25 MB file limit and
ten-audio-files-per-conversation limit remain.

Audio usage now separates server-measured, provider-reported, and billed
duration with explicit sources. Billing prefers provider duration and otherwise
uses measured duration. Successful and failed STT/TTS attempts are recorded
with safe error class, latency, bytes, User, Team, Agent, model, route, and
profile, without audio or transcript content. Duration coverage exposes missing
measurements instead of treating provider duration as a server measurement.
Usage Analytics shows measured minutes, failure rate, duration coverage, and
cost; Audio CSV includes the detailed ledger. PDF summaries, Excel **Audio
Usage**, email body, and scheduled reports include Audio accounting.

Focused Audio/Analytics/Automation validation passes (`74 passed`), focused
Ruff, Python compilation, TypeScript checking, and the memory-safe production
build pass. The complete service-free regression is clean (`1372 passed`, `1
deselected`). Browser acceptance with a real short file, duration-limit file,
provider failure, CSV, and scheduled report remains open.

The App-only development deployment passed health checks with the new runtime.
App, Line Bridge, Docling, and GPUStack are healthy. Inside the running App
container, `ffprobe` measured a generated 11-second WAV as `11.0` seconds and
the Audio service rejected it against a 10-second profile limit with
`duration_limit_exceeded`, before any provider request. The temporary test file
was removed. Authenticated browser and real-provider Acceptance Tests remain
open.

## 2026-11-30: Complete scheduled usage and cost reports

Scheduled report email now identifies its actual Daily, Weekly, or Monthly
schedule and reports LLM requests, reported/unavailable calls,
input/output/reasoning tokens, usage and pricing coverage, unpriced calls and
tokens, document processing, audio success/failure/duration, and leading
Team/User/Agent/mode/route/provider/model/profile breakdowns. Missing Price
Catalog coverage is displayed as **Unpriced**, never as a zero-cost service.

Excel now includes document and audio breakdown sheets plus separate model-call,
audio, and document ledgers. PDF and the Dashboard use the same Unpriced
semantics and include document/audio summaries. The policy editor keeps a
custom name, but automatically changes an untouched generated default name when
the schedule changes, preventing a newly created Daily policy from retaining a
default Weekly name. Existing policy names and schedules are not silently
changed.

Focused Usage Analytics and automation validation passes (`39 passed`). The
complete service-free regression passes (`1373 passed`, `1 deselected`),
TypeScript validation and the memory-safe production build pass, and both DOCX
manuals were rebuilt successfully. The unfiltered suite additionally exercised
the workspace-dependent PDF data test: all product tests passed, while one PDF
fixture produced pages with no extractable local-parser text; this is outside
the service-free contract and unrelated to reporting.

The App-only development deployment passed health checks; App, Line Bridge,
Docling, and GPUStack are healthy, liveness is `alive`, and readiness is
`ready`. A live-database, no-delivery smoke check generated the complete HTML,
PDF, and Excel artifacts for the existing Daily policy. It confirmed 23 model
calls, 18 reported and 5 unavailable calls, 20,866 tokens, 0 priced and 23
unpriced calls, truthful **Unpriced** HTML, document/audio sections, a 25,115-
byte PDF, and all 14 expected workbook sheets. No email was sent by this smoke
check; use **Run now** for browser/mail acceptance.

## 2026-11-30: Chargeback Phase 2

Usage Analytics now includes a System Administrator-only **Chargeback** tab.
It provides versioned policy for timezone, USD/THB display, shared monthly cost,
allocation method, default markup, Team budget/markup overrides, and budget
warning threshold. Open months show actual and linear month-end forecast by
Team. Existing Reports & alerts policies can deliver Team forecast-budget
alerts through authorized System or Team mail profiles.

Pricing gaps are derived from observed provider/model/profile/route mappings
and can prefill a new Price Catalog version. Historical model calls whose
immutable snapshot is Unpriced can be priced in an open Chargeback when a later
catalog version is effective for the call. The UI and Finance Data Quality
sheet disclose the count. This request-local calculation never mutates raw
usage; monthly close freezes it in the immutable Finance snapshot.

Manual USD/THB rates are immutable, effective-dated, and source-referenced.
Closing requires a completed month, 100% Usage and Pricing coverage, priced
successful Audio usage, and an effective FX rate in THB mode. It stores policy,
pricing outcome, allocation, markup, FX, data quality, revision, and SHA-256
digest. Void requires exact confirmation and a reason, retains the prior
snapshot, and allows a later revision. Finance Excel includes Summary, Team
Chargeback, User Usage Allocation, Agent Usage Allocation, and Data Quality.
Team chargeback is authoritative; User and Agent sheets intentionally show only
supporting variable-cost allocations.

Focused Chargeback, Usage Analytics, route, and automation validation passes
(`53 passed`). Focused Ruff, TypeScript checking, and the production build pass.
The complete service-free regression passes (`1387 passed`, `1 deselected`).
Authenticated browser acceptance, real Finance policy values, forecast alert
delivery, and closing/exporting a safe completed month remain open. Do not
close a live period or save invented budget, markup, shared cost, or FX values
as part of an automated smoke test.

The App-only development deployment passed health checks without rebuilding
GPUStack or enabling Ollama. App, Line Bridge, Docling, and GPUStack are
healthy; liveness returns `alive`, readiness returns `ready`, and the
unauthenticated Chargeback route correctly returns HTTP 401. A live-database,
read-only smoke check for 2026-11 found two Teams, 58 model calls, 68.97% Usage
coverage, 0% Pricing coverage, and 14 missing price mappings. No policy, budget,
markup, FX rate, closed period, or raw usage record was changed. These current
data-quality gaps correctly prevent period close until the Administrator
resolves them.

On 2026-11-30, the product owner reported browser acceptance after configuring
the Price Catalog: calculated cost, Pricing coverage, USD/THB display, PDF and
Excel exports, and emailed usage reports were tested successfully. This is
product-owner Acceptance evidence; it was not independently replayed by Codex
in that turn. Forecast-budget alert delivery and monthly close/void using a
safe completed period remain separate Finance acceptance steps.

## 2026-11-30: Agent Catalog controlled upgrade, approval, and rollback

Installed Catalog Agents remain explicitly version-pinned. Authorized Team
managers can now review a three-way diff across the installed Catalog baseline,
the current Team Agent, and the latest Catalog version. The diff classifies
Catalog changes, Team changes, conflicts, and preserved Team-local bindings.
MCP connection/allowlist values, web-search connection, sub-agent references,
and secret-like fields are redacted from browser responses; upgrade details are
not returned to ordinary Team members.

Preparing an upgrade creates a review-only private revision and clones all six
native binding families. Conflict handling is explicit (`preserve_team` or
`use_catalog`), while Team-local MCP, web search, sub-agent, and native binding
state is always retained. Model and MCP compatibility are revalidated. Generic
Edit, Publish, and Delete routes cannot bypass Catalog approval. A SHA-256
fingerprint of the reviewed revision and bindings is checked again at approval,
so unseen post-review changes fail closed.

Approval requires a reason and typed confirmation. The preparer cannot approve
their own request unless they are a System Administrator using the recorded
override. Approval preserves the stable Active Agent ID, atomically promotes
the revision with the existing binding rollback protection, and moves the
pinned installation version. Reject removes only the upgrade revision.
The latest applied upgrade retains an internal pre-upgrade Agent and binding
snapshot without integration credentials. Typed rollback restores that Agent,
the prior pinned version, and Team-local bindings; completed runs and Usage
history remain unchanged. Expired review revisions stop blocking a later plan.

Focused Catalog/revision/security validation passes (`71 passed`). Focused
Ruff and Python compilation, TypeScript checking, and the production build
pass. The complete service-free regression passes (`1396 passed`, `1
deselected`). Browser acceptance still requires a real Catalog v1→v2 upgrade,
Playground verification, separate-reviewer approval, and rollback. System-owned
template editing/version publication approval, emergency revocation, audit
query/export, and signed offline packages remain backlog work.

The App-only development deployment passed without rebuilding GPUStack or
enabling Ollama. App, Line Bridge, Docling, and GPUStack are healthy; liveness
returns `alive`, readiness returns `ready`, and the unauthenticated upgrade-plan
route returns HTTP 401. A read-only live database check found three Catalog
items, six active installations, zero available upgrades, and zero upgrade
requests. No Catalog version, Agent, installation, binding, or approval record
was created by the smoke check. Browser acceptance therefore needs an
authorized test Agent to publish as a newer Catalog version first.

The Team Catalog detail now always shows **Version & rollout** for an installed
Agent, including Installed/Latest version and explicit Up to date, Upgrade
available, or Awaiting approval state. Review upgrade and Rollback remain
visible but disabled with an explanation until their lifecycle prerequisites
exist; the product no longer hides those controls and leave users guessing.

After deployment, My Usage and scheduled automation exposed a MongoDB datetime
compatibility defect: stored Price Catalog effective dates may decode as naive
UTC while Usage request times are timezone-aware. `usage_pricing` now
normalizes occurrence, effective-from, effective-to, and retirement dates to
aware UTC before comparisons. A regression test covers naive MongoDB dates;
focused Usage/Automation/Chargeback validation passes (`54 passed`). The
App-only deployment is healthy, and a live read-only 90-day aggregation
completed without TypeError for 153 requests, 165 model calls, and 76,522
tokens. Liveness and readiness both return HTTP 200.

## 2026-11-30: System branding and Agent icons

System Administrators can manage the organization logo from **System
administration > System branding**. A public read-only branding endpoint lets
the sign-in page and application header use the logo before authentication;
upload and reset remain System-Administrator-only. PNG, JPEG, and WebP uploads
are limited to 2 MB, decoded by Pillow, stripped of metadata, resized, and
re-encoded as PNG. Logo normalization also trims transparent outer padding
before resizing, so artwork with a small visible mark inside a large transparent
canvas displays closer to the established default-logo scale without stretching
or changing its aspect ratio. Existing custom logos must be uploaded once more
to receive this normalization. Audit records contain actor, event, hash, and
size metadata, not the source upload.

The attempted per-user color-theme slice was rejected during browser review
because the product combines MUI, two Fluent UI generations, and legacy CSS;
partial theming produced inconsistent navigation, highlights, and text
contrast. All theme schema, profile UI, providers, CSS overrides, and theme
tests were removed. The established UI styling remains unchanged. A future
theme project must start from a complete design-token inventory and visual
acceptance matrix rather than changing individual component colors. Focused
branding/Agent icon/profile/Catalog/revision regression after the rollback
passes (`46 passed`); Python compilation, TypeScript checking, the production
build, and rebuilt Word manuals pass. The App-only rollback deployment is
healthy without rebuilding GPUStack or enabling Ollama. One experimental
`ui_preferences` field was removed from the development Users collection;
no user identity, role, Team, or profile contact field was changed.

Agent Info accepts a bounded Agent icon. The normalized icon is stored in the
Agent config, appears in Agent Management, Chat selection, and Agent Catalog,
and follows Catalog versions, upgrades, and rollback. Catalog diff responses
reduce image changes to `Custom icon` or `Default icon` and never return image
base64 in the change rows.

Focused profile/branding/Catalog/revision validation passes (`46 passed`),
Ruff on the new backend/test files, Python compilation, TypeScript checking,
the production build, and rebuilt Word manuals pass. The complete service-free
suite passes (`1412 passed`, `1 deselected`); the deselected PDF text-splitter
data fixture is the previously documented environment-dependent check. The
App-only development deployment passed without rebuilding GPUStack or enabling
Ollama. App, Line Bridge, Docling, GPUStack, MongoDB, MinIO, and Qdrant are
healthy; liveness is `alive`, readiness is `ready`, public branding returns the
default state, and unauthenticated branding mutation returns HTTP 401. Browser
acceptance remains required for the three workflows.

The later transparent-logo-padding refinement adds one focused normalization
test; the branding suite passes (`13 passed`), TypeScript checking and the
production build pass, and the App-only development deployment is healthy with
liveness `alive` and readiness `ready`.

Agent revision publishing now keeps its optimistic concurrency lock compatible
with Agents created before lifecycle fields were introduced. Such records are
already treated as Active by the rest of the application, but the publish lock
previously required an explicit `lifecycle_status: active` and incorrectly
reported a stale-revision conflict even when `update_at` matched the revision
baseline. The lock now accepts explicit Active or missing/null legacy status;
the exact baseline timestamp and absence of another publish lock remain
mandatory, so genuinely stale revisions still fail closed. Focused revision
and Agent-management security validation passes (`46 passed`).

Agent Catalog Governance now supports editing System-owned templates by
publishing a new immutable version; existing versions are never overwritten.
Unpublish remains reversible, Retire prevents new discovery/install/version/
upgrade while leaving installed Team Agents running, and Archive hides an
unused unpublished/retired entry only after a reason and exact typed
confirmation. Archive fails closed when an active Team installation or pending
upgrade exists and preserves version/audit history. Deleting an installed
Team-local Agent now closes the installation record and cancels its pending
upgrade state, preventing a stale Installed card. Focused Catalog, revision,
and Agent-management validation passes (`80 passed`); Python compilation,
focused Ruff, TypeScript checking, and the production frontend build pass.

Playground Integration execution now separates **Test** from **Live** and shows
Live **Ask** or **Full access** only when Live is selected. Test retains the
existing governed Mail simulation and blocks other write Integrations until a
simulator exists; read tools may still contact their configured sources. Live
allows policy-bounded Mail, REST, Messaging, Business Document, and write-capable
MCP tools. Ask requires an explicit confirmation for every Run and permits at
most one real write; Full access permits multiple writes during that Run. Both
remain subject to Agent/Team authorization, Integration bindings, Tool policy,
and Guardrails. Restart or changing the Agent resets the UI to Test/Ask.

The UI shows Integration capabilities enabled on the draft and categories
actually used after each Run; enabled does not imply that a binding exists.
Trace is authoritative. Trace and audit store mode, permission, safe Tool
name/source category, risk, status, timing, and argument-key metadata without
arguments, output, credentials, or prompts. Model text is no longer allowed to
claim a write succeeded when the authoritative Tool result says it was blocked,
failed, or simulated. True mid-Tool pause/resume approval is not implemented;
Ask is accurately labelled and implemented as approval before each Live Run.
Focused Playground/runtime/mail/security validation passes (`81 passed`),
Python compilation, focused Ruff, TypeScript checking, and the production
frontend build pass.

## 2026-12-01: External AI Gateway streaming usage compatibility

An Azure production Agent passed Playground but failed in Chat because the
MuleSoft route rejected streaming requests without
`stream_options.include_usage=true`. InsightSphere already added this option
before vendor normalization, but the generic OpenAI-compatible vendor policy
removed it. Gateway streaming now treats provider usage as part of the governed
External AI Gateway contract while direct compatible-provider routes retain
their existing behavior. The gateway conformance streaming probe sends the
same option, so this incompatibility can be detected before an Agent is used in
Chat.

Durable usage persistence is also tolerant of Mongo-compatible update
acknowledgements that omit PyMongo's optional `upserted_id` attribute. The
durable upsert remains authoritative; a reduced acknowledgement no longer
causes a post-write `AttributeError` or marks an otherwise successful request
as metering failed.

The Usage automation worker now normalizes MongoDB's naive UTC schedule dates
before comparing them with its timezone-aware UTC clock. This removes the
startup-cycle `TypeError` seen when an existing report or alert policy was due;
the report, alert, retry, and next-run behavior is otherwise unchanged.

Focused Gateway/vendor/usage/automation validation passes (`69 passed`). The
complete service-free regression passes (`1434 passed`, `1 deselected`), Python
compilation and focused Ruff (excluding the existing mixed-line-ending import
order finding in `approach.py`) pass, and the TypeScript production build
passes. The App-only development deployment passed health checks; App, Line
Bridge, Docling, and GPUStack are healthy, liveness is `alive`, and readiness
is `ready`. No App error was logged during the post-start worker interval.
Azure browser acceptance still needs one real Chat request through the affected
MuleSoft route, followed by confirmation that the usage event is present and no
related error appears in the App log.

The Azure Chargeback page subsequently exposed the same MongoDB datetime
boundary in effective FX rates: BSON dates decoded as naive UTC were compared
with the aware report time. Effective-from, effective-to, creation, retirement,
and close timestamps now pass through the existing UTC normalizer before Python
comparisons. Focused Chargeback/Usage/Automation validation passes (`56
passed`), and the complete service-free regression passes (`1435 passed`, `1
deselected`). The development App-only deployment is healthy, and a live
read-only Chargeback calculation completed against the current database with an
effective FX rate and no TypeError. Azure still needs browser acceptance after
deploying this follow-up.

Chargeback policy Time zone is now a searchable dropdown backed by the IANA
zones installed in the application runtime. Internal implementation-only zones
are filtered, UTC is listed first, and region grouping keeps the long list
readable. Existing settings retain the same IANA string contract, so no data
migration or Finance snapshot change is required. Focused Chargeback route and
domain validation passes (`34 passed`), the complete service-free regression
passes (`1436 passed`, `1 deselected`), and TypeScript plus the production build
pass.

Data Groups now carry an optional 500-character description and expose a
derived Knowledge contents inventory without copying source lists into the Data
Group document. Management cards show the description and current source count;
Details shows assigned Team documents and indexed Team websites with source
type, size/page count, processing state, and latest known index time. Existing
Data Groups remain valid with an empty description. The contents endpoint
requires the existing **Manage team data groups** permission and verifies Team
ownership. Focused Data Group/effective-access/external-publication validation
passes (`23 passed`), the service-free regression passes (`1442 passed`, `1
deselected` for the known image-only PDF fixture), and TypeScript plus the
production frontend build pass. Browser acceptance remains to create/edit a
description and compare the Details inventory with Team Knowledge uploads and
an indexed website. The App-only development deployment completed successfully;
App, Line Bridge, Docling, and GPUStack are healthy, and the live/readiness
endpoints return `alive`/`ready` with no App error in the post-start log window.

## 2026-12-03: Shared technical-answer blocks in Chat and Playground

Chat and Agent Playground now use one shared Markdown renderer for technical
answers. Fenced code, shell/PowerShell commands, SQL, JSON, YAML, configuration,
and multi-line output render in labelled, horizontally scrollable blocks with
syntax highlighting and an accessible per-block Copy/Copied control. Short
inline identifiers remain inline, unknown language tags fall back to a safe
plain-text block, and external links retain safe new-tab behavior.

The Chat answer pipeline no longer removes every fenced block while hiding a
chart payload. It removes explicit `chart-spec` blocks and JSON only when it
has the chart `option` and `height` shape, so ordinary SQL/JSON/code reaches the
renderer. Fenced and inline code is masked during HTML sanitization, restored
only as Markdown code, and then escaped by React; this preserves examples such
as HTML/XML without weakening raw-answer sanitization.

Ask, Chat, streaming Chat, and Playground add UI-only output guidance requesting
accurately tagged Markdown fences for technical content. Agent Invocation API
requests do not receive that guidance, preserving raw JSON/SQL response
contracts for programmatic clients. The service-free regression passes (`1443
passed`, `1 deselected` for the known image-only PDF fixture), focused Ruff and
Python compilation pass, and snapshot changes are limited to the intentional
UI prompt contract. TypeScript and the production build pass. The App-only
development deployment completed without rebuilding GPUStack; App, Line Bridge,
Docling, and GPUStack are healthy, liveness is `alive`, readiness is `ready`,
and no App error was logged in the post-start interval. Browser acceptance
should verify SQL, Bash, JSON, inline code, unknown-language fallback,
Copy/Copied state, normal chart rendering, and the same behavior in both Chat
and Playground.
