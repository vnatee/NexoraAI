# Agent modes

InsightSphere exposes two Agent modes. These are product contracts, not names
of the internal orchestration library.

## Knowledge Agent

A Knowledge Agent is focused on governed RAG:

- searches only the Knowledge scopes authorized for the current User and Team;
- answers with citations;
- supports private document attachments when enabled;
- does not receive REST, database, mail, business-document, messaging, MCP,
  chart, web-search, or sub-agent tools.

The backend enforces this boundary. Saving a Knowledge Agent sets Knowledge
search to `always`, disables every integration tool, and removes stored tool
IDs and allowlists from the Agent configuration. Existing integration
connection records are not deleted, but the Knowledge Agent cannot execute
them.

## Agentic Agent

An Agentic Agent uses the governed multi-step execution engine. It can combine
authorized Knowledge with explicitly enabled tools:

```mermaid
flowchart LR
    Chat --> Agentic[Agentic Agent]
    Agentic --> Model[Agent-selected LLM]
    Agentic --> Registry[Governed tool registry]
    Registry --> RAG[Permission-aware Knowledge]
    Registry --> API[REST integrations]
    Registry --> DB[External databases]
    Registry --> Mail[Mail and messaging]
    Registry --> MCP[MCP servers]
    Registry --> Sub[Bound Agentic sub-agents]
```

The selected model must have tested tool/function-calling support. Each tool
is still constrained by Team ownership, Agent binding, read/write risk,
server-side tool policy, guardrails, and metadata-only audit.

## Deployment policy

The default is per-Agent selection:

```bash
AGENT_MODE_POLICY=per_agent
```

Development operators may force all Agents to one mode:

```bash
AGENT_MODE_POLICY=knowledge
# or
AGENT_MODE_POLICY=agentic
```

The only accepted values are `per_agent`, `knowledge`, and `agentic`. The
previous runtime names and environment variable are not accepted.

## MCP and sub-agents

MCP uses Streamable HTTP. Team administrators manage connections from **Team
workspace → Team integrations**. Each Agentic Agent receives only enabled
connections owned by its Team and explicitly selected in its configuration.
Stored headers are encrypted with `APP_DATA_ENCRYPTION_KEY` and are never
returned by the API.

An Agentic Agent can delegate only to explicitly selected active Agentic
Agents in the same Team. The runtime propagates the parent run ID and Agent
stack, rejects cycles, and enforces the configured depth limit.

## Tool execution and audit

Tool policy limits total and per-tool calls, argument/output size, timeout,
exact tool names, and source prefixes. A denied call is returned as a
structured `policy_denied` result. Tools execute automatically within these
policies; write permissions and recipient/target constraints remain the
enforcement boundary.

Every root and delegated run gets a trace ID. Audit events contain only safe
identifiers, timing, status, tool/source names, argument field names, and
payload sizes. Raw prompts, arguments, tool output, responses, and credentials
are not persisted in Agent Audit.

## Schema migration

Application startup performs an idempotent MongoDB migration:

- old search-only records become `agent_mode=knowledge`;
- old tool-runtime records become `agent_mode=agentic`;
- Catalog snapshots/requirements and Usage metadata are migrated with the same
  mapping;
- records without a mode default to Knowledge;
- unknown values fail startup before partial conversion.

New API requests, configuration, analytics, and Catalog records use only
`agent_mode`. There is no request-time compatibility alias.
