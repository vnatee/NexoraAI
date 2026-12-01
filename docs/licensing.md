# Product licensing and entitlements

NexoraAI licensing is a separate layer from operational usage quotas. A license
answers which features and maximum capacities a deployment is entitled to use;
System, Team, and User quota policies continue to control consumption within
those entitlements. License processing must never rewrite quota configuration.

## Implemented foundation

`core/licensing.py` defines the first versioned claims model and deterministic
state evaluator. Unlicensed and Trial installations remain non-blocking for
development and evaluation. A verified commercial license is authoritative:
Named User capacity and the canonical runtime feature entitlements are enforced
by the Backend as well as reflected in the Portal.

The version 1 claims are:

| Claim | Purpose |
| --- | --- |
| `schema_version` | Exact supported schema version; currently `1` |
| `license_id` | Stable subscription/license identifier |
| `customer_id` | Stable customer identifier |
| `product` | Must be `nexoraai` |
| `edition` | Commercial edition identifier |
| `issuer` / `key_id` | Issuer and public-key rotation identifiers |
| `not_before` / `expires_at` | Timezone-aware ISO 8601 validity window |
| `grace_days` | Post-expiry grace duration, from 0 through 90 days |
| `features` | Bounded feature-name to boolean entitlement map |
| `capacities` | Bounded capacity-name to non-negative integer map; `null` means unlimited |
| `installation_id` | Optional stable installation binding |

Evaluation produces `unlicensed`, `active`, `grace`, `expired`, `revoked`, or
`invalid`, with a controlled reason code. Revocation takes precedence;
installation mismatch and a future `not_before` value fail closed as invalid.
UTC normalization makes boundary tests deterministic.

The parser is deliberately named `parse_verified_claims`: it validates schema
but performs no cryptographic verification. Arbitrary JSON must never be passed
to it as trusted input. The import path authenticates the complete NX1 document
with Ed25519 before passing its payload to this parser.

## Installation identity and Trial

Opening **System administration → License** creates one random Installation ID
in the `application_settings` collection. It survives application/container
restarts and is included in the normal MongoDB backup. It is not derived from a
MAC address, hostname, or ephemeral container ID.

A System Administrator may start the Trial once. Its timestamps are stored
atomically and it lasts exactly 14 days with no grace period. Restarting
containers does not restart it. Deleting or replacing the entire MongoDB
deployment can reset local state; preventing deliberate offline database
rollback requires a future activation service or trusted external state.

## Vendor key generation

Run the issuer tool only on a protected Nexora/vendor workstation. Never run it
inside a customer application container and never put the private key in this
repository:

```bash
.venv/bin/python scripts/license_key_tool.py generate-keypair \
  --private-key /secure/nexora-license/vendor-2026-private.pem \
  --public-key /tmp/vendor-2026.pem
```

Copy only `vendor-2026.pem` into the deployment's
`deploy/license-public-keys/` directory. PEM files in that directory are
Git-ignored and mounted read-only into the application. The filename stem must
equal the license claim's `key_id`. Retain old public keys while licenses signed
with them are still valid.

Create a claims file outside the repository:

```json
{
  "schema_version": 1,
  "license_id": "LIC-2026-0001",
  "customer_id": "CUSTOMER-001",
  "product": "nexoraai",
  "edition": "enterprise",
  "issuer": "nexora",
  "key_id": "vendor-2026",
  "not_before": "2026-09-08T00:00:00Z",
  "expires_at": "2027-09-07T23:59:59Z",
  "grace_days": 14,
  "features": {
    "runtime.builtin": true,
    "runtime.enterprise_gateway": false,
    "runtime.private_ai": true
  },
  "capacities": {
    "users": 100,
    "teams": 10,
    "agents": 50,
    "ha_replicas": 2
  },
  "installation_id": "COPY-FROM-THE-CUSTOMER-LICENSE-PAGE"
}
```

Issue the license into a new mode-0600 file:

```bash
.venv/bin/python scripts/license_key_tool.py issue \
  --private-key /secure/nexora-license/vendor-2026-private.pem \
  --claims /secure/nexora-license/customer-001.json \
  --output /secure/nexora-license/customer-001.nxlicense
```

The resulting `NX1.<payload>.<signature>` value may be imported only by a System
Administrator. The backend validates the signature, schema, dates, product, and
Installation ID, encrypts the raw key with `APP_DATA_ENCRYPTION_KEY`, and returns
only safe claims. Import and Trial actions create 365-day metadata-only audit
events without the raw key.

## Remaining slices

1. Add a directory picker/import flow for Entra and LDAP. Today a federated
   OIDC/SAML identity becomes a visible Pending application user after its first
   verified sign-in attempt; an administrator can then assign a seat. Existing
   Entra-only users can be created and assigned through User Management.
2. Apply the remaining canonical feature keys beyond the three runtime choices
   to their Portal pages and Backend routes.
3. Build the vendor-side License Generator from the canonical registry. It must
   collect validity dates, Named User capacity, and enabled features, then sign
   outside the customer deployment.
4. Define grace/read-only behavior, renewal, re-host, clock rollback, backup,
   recovery, and optional online revocation workflows. Expiry must never delete
   customer data or disable security, backup/export, or license administration.
5. Inventory third-party packages, images, fonts, icons, and MCP components;
   generate an SBOM and customer-facing third-party notices before commercial
   distribution.

## Approved Named User and runtime entitlement contract

- The first installation/bootstrap System Administrator occupies one auditable
  exemption slot. Every other human application user consumes one Named User
  seat, regardless of whether that person signs in through Local, Entra, OIDC,
  SAML, or more than one linked identity. Service API keys do not consume a
  human seat.
- Federated JIT discovery creates a Pending user; it must not consume a seat or
  create an authenticated product session until an administrator assigns one.
- The canonical runtime features are independent: `runtime.builtin`,
  `runtime.enterprise_gateway`, and `runtime.private_ai`. GPUStack can be used
  directly through a Built-in OpenAI-compatible provider without MuleSoft.
- A signed license containing canonical feature keys opts into fail-closed
  feature behavior. Older schema-v1 licenses containing only legacy short keys
  remain non-blocking until renewal.
- Disabled features hide their Portal controls and are rejected by Backend
  authorization. Configuration is retained for renewal and is never deleted by
  a license transition.

The canonical registry lives in `core/license_entitlements.py`. A future
vendor-side generator UI will read the same registry and collect validity
dates, Named User capacity, and enabled features before signing an NX1 license.

The seat store uses bounded, uniquely indexed slot documents rather than an
in-memory counter, so concurrent App replicas cannot allocate the same seat.
Revocation disables the user and revokes active sessions. Deleting a licensed
user releases the seat; the exempt bootstrap Administrator must transfer the
exemption before deletion. Startup and license import reconcile existing active
users and reject a renewal whose capacity is lower than the required seats.

Offline deployments must not make hidden activation or telemetry calls. If an
online activation service is added, the Portal and documentation must state
exactly which metadata leaves the deployment.
