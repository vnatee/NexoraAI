# Usage analytics

NexoraAI records provider-neutral operational metadata for LLM requests and
document processing. It does not store prompts, model responses, extracted
document text, credentials, or tool output in the analytics records.

## Access

- **Entire system** requires the System permission `View system dashboard` (or
  System Admin).
- **Team** requires membership in that Team and the Team permission `View team
  dashboard` (or System Admin).
- **My usage** is always forced to the signed-in application user. A supplied
  user ID cannot broaden this scope.

The backend applies these rules before querying MongoDB. The browser receives
aggregates, not the underlying usage records.

## Available views and filters

Open **Usage Analytics** from the Chat navigation. The first slice provides:

- LLM request, input-token, output-token, reasoning-token, and total-token
  counts;
- token breakdowns by model, provider, Agent, Team, and user;
- estimated USD cost, pricing coverage, unpriced tokens/calls, and cost
  breakdowns by model, provider, route, Agent, Team, and user;
- document and processed-page counts with breakdowns by processing provider,
  profile, file type, and document scope;
- document-processing breakdowns by user for authorized Team/System views and
  by Team for the System view;
- System, Team, and Personal views;
- date range (maximum 366 days) and daily/weekly/monthly buckets;
- Team/user filters where authorized, Agent/model filters for LLM usage, and
  provider/profile/file-type/document-scope filters for document processing.

## Cost accounting and exports

System Administrators manage **Price catalog** from Usage Analytics. A price
version has an effective date range and optional exact matches for provider,
provider/gateway ID, resolved model, LLM profile, and route. Empty dimensions
are wildcards. When more than one version matches, the most specific match is
used and then the latest effective start date. Versions are created and
retired; they are not edited in place. Retiring closes the effective range so
historical usage inside that range remains reproducible.

Two pricing methods are supported:

- **Provider token rates** — USD per one million normal input, cached input,
  and output tokens. Reasoning tokens are reported but not charged again when
  they are already part of provider output-token usage.
- **Local AI TCO** — hardware purchase less residual value over useful life,
  annual maintenance/operations, electricity adjusted by PUE, optional cloud
  GPU hourly cost, aggregate token throughput, and utilization. The resulting
  loaded hourly cost is converted to a blended USD-per-million-token estimate.

NexoraAI does not seed or scrape provider prices automatically. Administrators
must enter a documented contract, provider price-list version, or Local AI
assumption. Usage without a matching price remains **Unpriced** and is never
reported as zero cost. The displayed total is an estimate rather than a
provider invoice.

**Raw CSV** exports metadata, token counts, price status, cost components, and
the applied price version under the same System/Team/Personal ACL and filters
as the page. It does not include prompts, responses, Knowledge, tool data, or
credentials. **Excel report** provides LLM, document, and audio summaries,
dimension breakdowns, and separate raw ledgers for model calls, audio usage,
and document processing. **PDF report** exports the readable management
summary, data coverage, document processing, audio usage, and top LLM
breakdowns. Currency is USD in this slice; THB conversion is deferred.

The **Audio** view reports requests, measured transcription minutes, failed
requests, duration coverage, route/profile/model breakdowns, and estimated USD
cost. The App measures duration locally before STT. Provider-reported duration
is retained separately and is preferred for billing; measured duration is the
fallback when the provider omits usage. **Audio CSV** includes measured,
provider-reported, and billed seconds, their sources, status, safe error class,
bytes, and latency. It never includes audio or transcript content. PDF reports
include the Audio summary, and Excel reports include an **Audio Usage** ledger.
Scheduled reports use the same data.

## Chargeback

System Administrators use the **Chargeback** tab to turn the open Usage ledger
into a governed monthly Finance view. Open months remain forecasts; they are
not invoices and can change as new usage, prices, Audio duration, allocation
policy, or FX versions arrive.

The control plane provides:

- a 90-day list of observed provider/model/profile/route mappings that have no
  matching effective Price Catalog version, with a prefilled **Create price
  version** action;
- a versioned policy for IANA timezone, USD or THB display, shared monthly USD
  cost, shared-cost allocation by estimated cost, tokens, or equal active/
  configured Teams, default markup, and Team budget/markup overrides;
- linear month-end variable-cost forecasts, full-month shared-cost forecasts,
  Team budget usage, and hourly automated forecast-budget alerts through the
  existing authorized Reports & alerts mail policy;
- immutable manual USD/THB rate versions with effective dates and a required
  source reference; rates are never scraped or changed automatically;
- an explicit monthly close action and an audit-preserving Void action; and
- Finance Excel with Summary, Team Chargeback, User and Agent variable-usage
  allocation, and Data Quality sheets.

A month can close only after it has ended, LLM Usage and Pricing coverage both
reach 100%, every successful Audio request is priced, and an effective FX rate
exists when THB mode is selected. Closing stores the policy, Price Catalog
outcome, allocation, markup, FX and data-quality snapshot with a SHA-256 digest.
It does not modify the raw Usage ledger. Voiding retains the original snapshot
and requires a reason; a later close creates a new revision.

If an immutable historical model call was recorded as **Unpriced**, an open
Chargeback may calculate it using a later Price Catalog version whose effective
date covers that call. The Dashboard states how many calls were priced this way.
This calculation is request-local: the original Usage ledger and its Unpriced
snapshot remain unchanged. Closing the month freezes the calculated result and
the supporting data-quality evidence in the Finance snapshot.

Team chargeback is the authoritative allocated amount. User and Agent sheets
are supporting variable-usage allocations and deliberately do not redistribute
Team shared cost or markup. Forecasts scale observed variable cost linearly by
elapsed month time and include the full configured monthly shared cost; they
are planning estimates, not guaranteed provider bills.

## Automatic reports and alerts

System Administrators use **Reports & alerts** to create System or Team
policies. A policy selects a daily, weekly, or monthly schedule, IANA timezone,
mail profile, authorized recipients, and PDF/Excel attachments. System policies
may use only a System Mail Profile. Team policies may use only a shared Mail
Profile belonging to that Team. A recipient
must still be active, have a valid email address, and be authorized to view the
System or Team report when delivery occurs.

Alerts can monitor a monthly USD budget, Usage coverage, and Pricing coverage.
The minimum model-call threshold prevents low-volume coverage noise; the
cooldown prevents repeated messages for the same condition. Delivery and alert
history stores operational metadata only. A MongoDB lease and idempotency key
prevent duplicate scheduled reports when more than one App replica runs the
worker. **Run now** sends only the selected policy and records a separate manual
delivery run. The email body states its actual schedule and includes reported
and unavailable model calls, input/output/reasoning tokens, pricing gaps,
document processing, audio success/failure/duration, and the leading Team,
User, Agent, route, provider, model, and profile breakdowns. Complete ledgers
remain in the attachments. A report with no matching Price Catalog rate shows
**Unpriced**, not `$0`, because missing pricing must not be presented as free
usage.

Records created before this feature remain visible, but dimensions that were
not stored historically appear as `Unknown`. Legacy Azure Document
Intelligence page records are included in System and Team summaries when they
can be scoped safely. They are excluded from Personal reports because the old
schema stored an email rather than an immutable application user ID. In
authorized aggregate breakdowns, dimensions that cannot be attributed safely
are labeled `Unknown / legacy`; the application does not infer an identity from
the historical email value.

## Validation

1. Assign `View system dashboard` to a System role, or use a System Admin.
2. For a Team manager, assign `View team dashboard` in the Team role.
3. Send Chat and Ask requests through at least two Agents/models.
4. Upload and index documents through two configured processing profiles.
5. Open **Usage Analytics**, change the View and date bucket, and verify the
   LLM totals and breakdowns.
6. Open **Document processing** and verify provider, profile, file type, and
   document-scope filters. In System view verify Team and User breakdowns; in
   Team view verify only User; in My usage verify neither User nor Team is
   shown.
7. Verify a Team viewer cannot request another Team, and a normal user selecting
   My usage sees only their own records.
8. As System Admin, add one provider-token price version and one Local AI TCO
   version. Verify matching usage is priced and unmatched usage stays Unpriced.
9. Export Raw CSV, Excel, and PDF reports, then verify their scope, date range, cost
   disclaimer, and absence of prompt/response content.
10. Create a disabled report policy, verify its Team/mail/recipient validation,
    enable it, select **Run now**, and confirm the attachments and Run history.
11. Set a temporary coverage threshold above the current value and confirm one
    alert and its delivery status; restore the intended threshold afterward.

Focused automated tests:

```bash
.venv/bin/pytest -q tests/test_token_usage.py tests/test_usage_pricing.py tests/test_usage_analytics.py tests/test_usage_analytics_routes.py tests/test_usage_automation.py
```

## Deferred work

Provider billing reconciliation/import, THB conversion policy, closed
chargeback periods, markup/shared-cost allocation, tool/error/latency
telemetry, retention/rollups, and database indexes for very large deployments
remain follow-up slices.
