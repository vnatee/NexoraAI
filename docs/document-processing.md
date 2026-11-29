# Document Processing and OCR

NexoraAI can select a document processor at ingestion time without changing the
existing Azure deployment configuration. If no managed profile is marked as
default, uploads continue to use the parser selected by the current environment
variables.

## Providers

- **Built-in Document Processor (CPU)** is the system default and requires no
  GPU. It uses lightweight local parsing for machine-readable PDF and text
  formats, then the local Docling service for scanned PDF, Office documents,
  images, layout, and tables. The service runs in its own container so its ML
  dependencies do not enlarge the application container.
- **Azure Document Intelligence** can be added by a System Administrator when
  the deployment has `AZURE_DOCUMENTINTELLIGENCE_*` configuration and an Azure
  credential. It is not created as a second system default.
- **External Docling Service** connects to a separate Docling instance. The system Built-in CPU provider already uses the bundled Docling service.
  Service mode is recommended because it keeps the large ML runtime outside the
  web container. Embedded mode is intended for development only.
- **PaddleOCR / PaddleX API** calls self-hosted General OCR or Layout Parsing.
- **Google Document AI** calls a configured OCR/Layout/Form processor through
  the regional REST API using encrypted Service Account credentials.
- **Generic OCR REST API** connects an internal/local OCR service using
  multipart or Base64 JSON and configurable response-field mappings.

Provider, profile, and routing-rule administration is under **System
Administration > Document processing** and requires a system administrator.
Test the provider before assigning it to a profile used by an enabled rule.

Uploads create persistent processing jobs and expose the current OCR, chunking,
embedding, indexing, or failure state in Personal, Team, and Global upload UI.
See `docs/ingestion-jobs.md` for status, recovery, Retry, and access-control
details.

The provider card intentionally shows only a short format summary and CPU/no-GPU
badges. **View details** lists the supported extensions and limitations. The
built-in processor does not accept encrypted documents or legacy DOC, XLS, and
PPT files. CPU OCR is suitable for standard workloads; large scanned batches
should use an external, cloud, or GPU-backed processing provider.

The portable runtime stores Docling artifacts in the persistent
`nexora_docling_models` volume and downloads RapidOCR checkpoints for Thai and
English before Docling starts. Its default memory limit is 4 GB, model loading
at boot is disabled, and idle models unload after five minutes. These limits can
be overridden for larger workloads.

## Routing rules

Personal, Team, and Global uploads default to **Auto — use routing rules**.
Rules resolve an exact team before the upload scope and `all`; exact file
extensions precede `*`, and priority resolves remaining order. Each rule chooses
a processing profile and controls whether an unavailable profile continues to
another rule, uses the fallback chain, or fails the upload.

Use **Explain Route** to preview a filename, scope, and optional team before
activating a rule. Enabled rules with the same scope, file specificity, and
priority cannot overlap. A system administrator may manually select a profile
on an upload; the backend independently enforces this permission.

For compatibility, an unmatched upload uses the legacy Default profile when it
supports the extension, then the startup Azure/local parser configuration.

Profile creation is protected against accidental double submission. While a
save is in progress the dialog is locked and displays `Saving…`; repeated HTTP
requests from the same dialog are idempotent. Profile names must also be unique
without regard to letter case. Existing duplicates from an older application
version are left untouched so administrators can first verify routing-rule
references and then delete only the unwanted profile.

## Built-in Docling Serve

The portable runtime starts Docling automatically as the built-in CPU document
processor. Its default resource limits can be adjusted with `DOCLING_CPUS` and
`DOCLING_MEMORY_LIMIT`. To run only the standalone OCR template during
development:

```bash
docker compose -f docker-compose.ocr.yml up -d
```

The API is published at `http://localhost:5001`. Use the URL that is reachable
from the backend process:

- backend and Docling in the same Compose network: `http://docling:5001`
- backend running directly on the host: `http://localhost:5001`
- backend in a dev container: normally `http://host.docker.internal:5001`

The image is large and downloads local model artifacts on first use. Pin
`DOCLING_SERVE_IMAGE` to an approved version or digest for production.

To embed Docling in the backend instead, start with:

```bash
INSTALL_LOCAL_OCR=true ./app/start.sh
```

This installs `app/backend/requirements-ocr.txt` and materially increases the
backend environment size.

## Create the default local OCR profile

1. Add an **External Docling Service** provider when a separate Docling instance is required.
2. Enter the reachable service URL and select **Test**.
3. Add a processing profile, choose the provider, and list the extensions to
   route to it, for example `.pdf,.png,.jpg,.jpeg,.tiff,.docx,.pptx,.xlsx`.
4. Add OCR language codes such as `th,en`, then mark the profile as default.
5. Upload a scanned test document and verify that chunks are searchable.

The Docling adapter first requests structured DoclingDocument JSON. Structured
elements are grouped by their provider-neutral `prov.page_no` value, tables are
rendered as Markdown on their source page, and the normalized pages flow through
the existing chunk/citation contract. PDF citations therefore use the original
page number without coupling extraction to Azure AI Search. Docling Serve
versions that reject JSON output are retried with a separate Markdown request;
that compatibility result is treated as one logical page and should be upgraded
for page-accurate citations.

## Indexed processing metadata

Normalized pages carry a small provider-neutral metadata contract into chunks.
The Azure AI Search adapter currently stores only these allowlisted fields:

- `processingProvider`: the managed provider name, or the system fallback name
- `processingProfile`: the managed profile name, when a profile selected it
- `processingConfidence`: a finite numeric page confidence when the provider
  returns one

Provider responses, table structures, configuration, credentials, and other
arbitrary metadata are not copied into search documents. Existing Azure Search
indexes receive the three optional fields additively before the first upload in
each application process. Existing indexed documents remain valid but do not
gain metadata automatically; upload/re-index them when metadata is required.
The normalized chunk keys remain independent of Azure field names so a future
local vector adapter can map the same contract into its own payload schema.

See `docs/ocr-provider-contract.md` for Generic API, PaddleOCR and Google
Document AI configuration details.
