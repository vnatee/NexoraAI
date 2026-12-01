# Portable local runtime

`docker-compose.local-runtime.yml` runs a complete self-hosted NexoraAI data
plane on one Docker host. The same stack can run on a developer machine or an
Azure Linux VM:

- NexoraAI application and production frontend bundle
- MongoDB for identities, Teams, configuration, jobs, and document metadata
- MinIO for Knowledge source objects
- Qdrant for vector retrieval
- Ollama with BGE-M3 embeddings and a local chat model
- Integration Controller for System Admin-managed Azure MCP instances
- built-in CPU document processing with lightweight parsers and Docling

Azure remains supported. This Compose file is one deployment option; the
provider environment variables can still point NexoraAI at Azure OpenAI,
Azure AI Search, Azure Storage, and Cosmos DB in a different deployment.

The single-host local stack disables the optional Azure Cosmos-native Chat
History provider and enables the MongoDB-backed server history provider.
Conversation history is synchronized between browsers and is isolated by the
stable authenticated application user ID. Records include an absolute
`expires_at` value and are removed by a periodic application cleanup worker.
The worker removes attachment objects, extracted chunks, attachment metadata,
and then the conversation. Citations and Draw.io artifacts are stored inside
the conversation and disappear with it. A MongoDB TTL index is deliberately
not used for conversation rows because it could remove the parent before those
dependencies. The default is 90 days from the latest conversation update.

System Administrators can change the platform maximum under
**Administration → System chat history**. Team administrators with `Manage
agents` can choose a shorter Team period under **Team settings → Team chat
history**, but cannot extend it beyond the System policy. Available values are
30, 90, 180, 365 days, and **No expiry** where the parent policy permits it.
Lowering a policy recalculates expiry
for existing affected conversations. `CHAT_HISTORY_RETENTION_DAYS` supplies the
initial System default and `CHAT_HISTORY_CLEANUP_INTERVAL_SECONDS` controls the
cleanup interval; saved Portal settings survive restarts in MongoDB.
User deletion runs the same cascade immediately. A separate 365-day audit
collection stores only actor, time, reason, and deleted conversation/attachment
counts; it never stores removed content.

## Prepare secrets

Copy the template to an ignored file:

```bash
cp docs/local-runtime.env.example .env.local-runtime
```

Generate independent values and replace every `replace_with_*` entry:

```bash
openssl rand -hex 24
openssl rand -hex 24
openssl rand -hex 24
openssl rand -hex 32
openssl rand -hex 32
openssl rand -hex 32
.venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Use the generated values for the MongoDB root password, MongoDB application
password, MinIO access key, MinIO secret key, Integration Controller token,
one-time local-auth bootstrap token, and `APP_DATA_ENCRYPTION_KEY`, respectively.
Set `AZURE_MCP_IMAGE` to a verified digest of Microsoft's official image during
initial installation; the image is not pulled until Azure is enabled. Keep the Fernet key stable
for the lifetime of the deployment; changing it makes stored provider and Entra
secrets unreadable.

### Dev Container Docker credentials

The repository Dev Container sets `DOCKER_CONFIG=/home/vscode/.docker-nexora`.
This prevents Docker from using VS Code's temporary `dev-containers-*`
credential helper, which can become stale after a host or Dev Container restart
and block even public image pulls. Rebuild the Dev Container once after this
setting changes. Public registries require no login; for a private registry,
run `docker login <registry>` inside the Dev Container and never copy its
Docker configuration into the repository.

## Select a deployment mode

Use the `./nexora` launcher so every command receives the same Compose files.
This avoids accidentally starting Ollama beside an enterprise private-model
stack or forgetting an enabled overlay.

```bash
cp docs/nexora-runtime.example .env.nexora-runtime
```

Set exactly one `MODE` in the ignored `.env.nexora-runtime` file:

| Mode | Model runtime started by InsightSphere | Intended use |
| --- | --- | --- |
| `local-simple` | Ollama and the configured local models | developer, evaluation, small single-host installation |
| `private-enterprise` | GPUStack control plane; vLLM runs on registered GPU workers | governed private production model service |
| `external-gateway` | none | an existing MuleSoft or other enterprise AI gateway |

Optional comma-separated `FEATURES` are `tls`, `ocr`, and `datadog`. The legacy
`ocr` switch remains accepted for configuration compatibility; the built-in CPU
document processor now starts by default. The
Datadog feature also requires `DATADOG_COMPOSE_FILE` to name the operator-owned
Compose overlay. The runtime file contains only deployment selections. Keep all
passwords, tokens, and encryption keys in the protected env file.

Validate the selected stack without starting it:

```bash
./nexora preflight
```

Preflight also reports unsafe host conditions relevant to the portable stack,
including the known pinned MongoDB/kernel conflict, low Docker-disk capacity,
insufficient build memory, and an 8 GB all-in-one host without swap. Memory
validation uses **free** swap rather than installed swap: a swap file that is
already full does not make an App build safe. Private Enterprise App builds
require at least 4 GiB combined available RAM and free swap after Docling stops.

## Start

The first start builds the application image and downloads BGE-M3 plus the
configured local chat model. It can therefore take several minutes and use
multiple gigabytes of network and disk space.

```bash
./nexora up
```

Follow startup and model-download progress with:

```bash
./nexora logs app ollama-models
```

For `private-enterprise`, start the infrastructure first. Configure GPUStack,
register its worker(s), and deploy the approved vLLM chat and embedding routes
before starting the complete application:

```bash
./nexora infra up
# Configure GPUStack workers and vLLM routes through its private admin UI.
./nexora up
```

This ordering is deliberate for a new installation. InsightSphere does not
install GPU drivers or deploy model artifacts, and a GPU worker may be on a
different private host. `./nexora infra up` never starts the Portal/API.
When changing modes, the launcher removes containers that are no longer part
of the selected topology, but it never removes their named data volumes.

Open `http://127.0.0.1:50505`. Create the first local administrator using the
one-time bootstrap token. Then remove `LOCAL_AUTH_BOOTSTRAP_TOKEN` from the env
file and recreate only the application container:

```bash
./nexora recreate app
```

The bootstrap endpoint remains closed after the first local identity exists,
but removing the token reduces exposure and prevents accidental reuse.

## Deploy an application update

For an existing installation, use the guarded application deployment instead
of rebuilding the complete infrastructure:

```bash
./nexora deploy app
```

The command stops bundled Ollama when the selected mode does not use it,
temporarily stops Docling, App, and Line Bridge to free build memory, builds
the shared App image once, and recreates only App and Line Bridge from that
image. In Private Enterprise mode GPUStack remains online; the launcher
captures its container identity, start time, and restart count and fails the
deployment check if they change. It then restores Docling without rebuilding it
and refreshes the TLS gateway when TLS is enabled. Every recreated service must
pass its health check. If the new App does not become healthy, the launcher
recreates App and Line Bridge from the previous image ID and reports the failed
deployment.

Private Enterprise also gives the GPUStack container a lower OOM-kill score.
This is a last-resort host-pressure guard, not a substitute for sufficient RAM
and free swap. If preflight fails, increase capacity or free memory before
deploying; do not repeatedly retry the build while model traffic is active.

`./nexora up` and `./nexora infra up` remain initial-installation and topology
reconciliation commands. Do not use them for a routine App-only update on a
memory-constrained all-in-one VM.

The loopback HTTP address is for installation and host-local maintenance. Before
allowing remote users, enable the production TLS gateway described in
[`production-tls.md`](production-tls.md). It uses a certificate supplied by the
deployment operator, redirects HTTP to HTTPS, and leaves the stateful services
on the private Compose network.

The Integration Controller is also started on day one but publishes no host
port and creates no Azure MCP instances until a System Administrator enables a
managed Azure connection. It is the only service with Docker socket access.
Protect `INTEGRATION_CONTROLLER_TOKEN`; do not reuse the Fernet key or another
application credential. See [`azure-drawio-mcp.md`](azure-drawio-mcp.md).

## Trial and offline license

System Administrators can open **System administration → License** to copy the
stable Installation ID, start the one-time 14-day Trial, or import an NX1
offline license. Put only approved vendor Ed25519 public keys in
`deploy/license-public-keys/` and recreate the application container after
adding or rotating a key. The directory is mounted read-only; `*.pem` files are
Git-ignored. Keep the signing private key exclusively in the vendor licensing
environment. See [`licensing.md`](licensing.md).

## Built-in CPU document processor

Docling starts with the portable runtime and does not require a GPU. RapidOCR
checkpoints for Thai and English are prepared in the persistent
`nexora_docling_models` volume before the service starts. The
application first uses lightweight extraction for machine-readable PDF and then
uses Docling for scanned PDF, Office documents, images, layout, and tables.

In **System Administration → Document processing**, use **Test** on **Built-in
Document Processor (CPU)** to verify `http://docling:5001`. The application and
Docling share the Compose network; do not expose the Docling port publicly.
Large OCR workloads should use an external, cloud, or GPU-backed processor so
they do not compete with the application VM.

## Observability readiness

The base runtime is ready for monitoring but does not install or contact
Datadog. It starts with `OBSERVABILITY_PROVIDER=none`, emits structured JSON
application logs, and exposes detail-free `/health/live` and `/health/ready`
endpoints. OpenTelemetry export can be enabled in a later production change
window without changing application features.

See [`observability-readiness.md`](observability-readiness.md) for the portable
contract. When the production monitoring design is approved, follow the
operator-owned [`datadog-monitoring.md`](datadog-monitoring.md) installation,
verification, and rollback guide.

## Stop, upgrade, and preserve data

Stop containers without deleting state:

```bash
./nexora down
```

Application state is held in five named volumes: MongoDB (including Chat
history), MinIO, Qdrant, Ollama, and temporary chat attachments. Never use
`down --volumes` against a
deployment whose data must be retained. Back up MongoDB, MinIO, and Qdrant as a
consistent set before an upgrade. Source objects and vector records alone are
not a replacement for MongoDB authorization metadata.

During shutdown the controller removes the ephemeral Azure MCP instances.
Enabled managed connections are recreated from encrypted MongoDB configuration
after the stack starts again.

Use the validated backup/restore workflow in
[`local-backup-restore.md`](local-backup-restore.md). It briefly stops the
application writer, creates logical MongoDB and MinIO backups plus native
Qdrant snapshots, and validates a checksummed manifest. Credentials and
`APP_DATA_ENCRYPTION_KEY` are deliberately excluded and must be protected
separately.

Changing the embedding model or dimension requires a new Qdrant collection
and re-indexing. Changing storage or search providers does not migrate data
automatically.

## Azure VM deployment

The Compose stack can run unchanged on an Azure VM. For a production VM:

1. Keep MongoDB, Qdrant, Ollama, and the MinIO API on the private Compose
   network, as this file does by default.
2. Put HTTPS ingress (Application Gateway, Front Door plus a private origin, or
   the provided [`production-tls.md`](production-tls.md) Compose gateway) in
   front of the application.
3. Set `NEXORA_BIND_ADDRESS` only when the host firewall and network security
   group restrict access appropriately. Do not expose MinIO Console publicly.
4. Store the env file in a protected location or inject secrets from a secret
   manager; never bake it into the image.
5. Use managed disks and tested volume-level backups. Configure monitoring,
   log retention, patching, and restore drills.
6. Attach a supported GPU or move Ollama to a private GPU host for production
   throughput. CPU mode is intended primarily for evaluation and light loads.
7. Run `./nexora deploy app` for routine feature updates. On an 8 GB all-in-one
   VM, configure swap or move document/model runtimes to separate hosts before
   running concurrent builds and production traffic.

For governed multi-GPU model serving, use the optional
[`private-model-control-plane.md`](private-model-control-plane.md) overlay. It
keeps GPUStack/vLLM lifecycle separate from the application while model traffic
continues through the Enterprise AI Gateway policy boundary.

For multi-node/high-availability operation, move stateful services to managed
or clustered equivalents and deploy the application image to an orchestrator.
This single-host runtime does not provide database replication, automatic
failover, or zero-downtime upgrades. TLS termination is available through the
optional production overlay; it is not enabled by the base Compose file.

## Smoke test

1. Confirm `docker compose ... ps` reports the application and dependencies as
   healthy, `/health/live` returns HTTP 200, `/health/ready` returns HTTP 200,
   and `/config` reports local runtime, MinIO, Qdrant, and the local embedding
   provider.
2. Bootstrap the administrator, remove the token, restart the app, and sign in.
3. Create a Team and Data Group. Upload distinct Personal, Team, and Global
   documents and wait for **Indexed**.
4. Retrieve and open citations from each allowed scope; verify a second user
   outside the Team/Data Group cannot retrieve or open Team content.
5. Restart the full stack without deleting volumes and repeat retrieval.
6. Delete one source and confirm both its object and vector results disappear.
7. Test backup restore on a disposable deployment before production use.
8. Create a Chat, reload it from **Recent chats** in another browser session,
   then set a short test retention period in **Administration → System chat history**
   and confirm owner isolation and expiry cleanup. Restore the intended policy
   after the test.
