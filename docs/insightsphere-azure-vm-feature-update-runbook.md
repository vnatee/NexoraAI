# InsightSphere Azure VM Feature Update — Quick Runbook

Use this runbook to deploy an approved InsightSphere branch, tag, or commit to
the existing Azure VM installation at `/opt/insightsphere/NexoraAI`.

## 1. Before the update

Connect to the VM and open the application directory:

```bash
ssh azureuser@<VM-HOSTNAME-OR-IP>
cd /opt/insightsphere/NexoraAI
```

Confirm that the checkout has no unexpected local changes. Stop and review any
output from the first command; do not discard VM changes automatically.

```bash
git status --short
git rev-parse HEAD | tee ../last-known-good-commit.txt
df -h
./nexora ps
```

Create and validate a coordinated application-data backup:

```bash
python3 scripts/local_runtime_backup.py backup \
  --env-file .env.local-runtime

BACKUP_ARCHIVE=$(ls -1t backups/nexora-backup-*.tar.gz | head -1)
python3 scripts/local_runtime_backup.py validate \
  --archive "$BACKUP_ARCHIVE"
```

Keep `.env.local-runtime` and `APP_DATA_ENCRYPTION_KEY` in the approved secret
backup location. They are intentionally not stored in the application backup.

## 2. Deploy the approved version

Replace `<APPROVED-BRANCH>` with the branch supplied in the release handoff.
For a fixed release, check out the approved tag or commit instead.

```bash
git fetch origin --tags --prune
git checkout <APPROVED-BRANCH>
git pull --ff-only origin <APPROVED-BRANCH>
git log -1 --oneline
./nexora preflight
```

For normal backend/frontend feature updates, use the guarded App-only deploy.
It performs preflight checks, keeps GPUStack online, builds only the App image,
waits for health, restores temporarily stopped heavy services, and rolls the App
back when health verification fails:

```bash
./nexora deploy app
```

Use the full update only when the release changes Compose files, dependencies,
the Integration Controller, GPUStack integration, or another service:

```bash
./nexora up
```

### Release note: Agent Mode and licensing schema migration

The current release performs an idempotent MongoDB migration during App
startup. It changes persisted Agent Mode names from `legacy`/`langgraph` to
`knowledge`/`agentic` in Agents, Catalog versions, and Usage metadata, then
removes the old `runtime` field. It also creates additive indexes/collections
for Named User seats, Audio attachments, Evidence Matrix jobs, Usage automation,
Chargeback, and branding. If a commercial license is already installed, active
users are reconciled into bounded Named User seat records; startup logs an
administrative error rather than deleting or disabling users when capacity is
insufficient.

There is no separate migration command. `./nexora deploy app` runs it once the
new App starts. Do not roll only the application code back to a version that
expects `legacy`/`langgraph`. For that cross-schema rollback, restore the
coordinated pre-update backup as well, accepting that later customer changes
will be lost.

Do not replace `.env.local-runtime` during a normal code update. Keep the
existing runtime mode and external GPUStack configuration unless the release
handoff explicitly requires a reviewed configuration change.

## 3. Verify the deployment

```bash
./nexora ps
curl -fsS http://127.0.0.1:50505/health/live
curl -fsS http://127.0.0.1:50505/health/ready
./nexora logs app
```

Expected results:

- `app` and required infrastructure services report `healthy`.
- Live returns `{"status":"alive"}`.
- Ready returns `"status":"ready"`.
- Recent application logs contain no repeated startup error.
- Sign-in and one representative Chat or Playground test succeed.

Record the deployed commit:

```bash
git rev-parse HEAD
```

## 4. Roll back the application

Use the recorded commit only after confirming that the release supports a code
rollback:

```bash
cd /opt/insightsphere/NexoraAI
PREVIOUS_COMMIT=$(cat ../last-known-good-commit.txt)
git checkout "$PREVIOUS_COMMIT"
./nexora deploy app
./nexora ps
curl -fsS http://127.0.0.1:50505/health/ready
```

Restore application data only for a documented incompatible migration or data
incident. A data restore can remove valid changes made after the backup.

## 5. Never do this during a normal update

- Do not run `docker compose down --volumes`.
- Do not delete MongoDB, MinIO, Qdrant, or GPUStack volumes.
- Do not overwrite `.env.local-runtime` or rotate
  `APP_DATA_ENCRYPTION_KEY` casually.
- Do not commit or copy credentials, customer documents, prompts, or tool
  outputs into Git.
- Do not force-pull over an unexplained dirty VM checkout.

If Docker requires elevated permission on this VM, prefix only the affected
Docker-backed `./nexora` or backup command with `sudo` according to the VM's
approved operating procedure.
