# n8n-nodes-empowsec

An [n8n](https://n8n.io/) community node for [EmpowSec](https://empowsec.com) (security awareness
training, phishing simulation and mail security). Use it in n8n workflows to:

- **MSPs and resellers (Partner API)**: create, update, suspend and delete client companies, set and
  sync seat allocations, manage the users of a client, read usage, training, phishing, SMS and voice
  reports across all clients, and work through dead accounts.
- **Organizations (Company API)**: list, add, change and remove members, read training and phishing
  results per member, read company reports and risk scores, and read mail security governance evidence,
  evidence exports and SIEM connectors (list, get, health, pause, resume, test).

The node calls only operations of the published
[OpenAPI description](https://app.empowsec.com/docs/api/openapi.yaml) through n8n's own HTTP helpers.
It has no runtime dependencies, sends nothing anywhere else and has no telemetry.

## Contents

- [Install](#install)
- [Credentials](#credentials)
- [Operations](#operations)
- [Example workflows](#example-workflows)
- [Errors, retries and rate limits](#errors-retries-and-rate-limits)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Publishing](#publishing)

## Install

Self-hosted n8n (1.x or 2.x): **Settings > Community Nodes > Install**, enter `n8n-nodes-empowsec`,
and confirm. Follow the n8n guide
[Install community nodes](https://docs.n8n.io/integrations/community-nodes/installation/) for queue
mode or Docker setups.

Until the package is on npm, build it from this repository and load it as a custom node:

```bash
git clone https://github.com/empowsec/empowsec-msp-toolkit.git
cd empowsec-msp-toolkit/n8n
npm ci && npm run build && npm pack
# then, in your n8n user folder (~/.n8n/custom or N8N_CUSTOM_EXTENSIONS):
npm install /path/to/n8n-nodes-empowsec-0.1.0.tgz
```

## Credentials

The node has two credential types. Choose one with **Authentication** in the node.

### EmpowSec API (API key)

| Field    | Value                                                                                                                                                           |
| -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| API Key  | A **Partner API key** (`rsk_...`) from the partner portal under **API Access**, or a **Company API key** (`csk_...`) from the API page of your company settings |
| Base URL | `https://app.empowsec.com` (change only when EmpowSec support asks you to)                                                                                      |

The key is sent as `Authorization: Bearer <key>` and is stored encrypted by n8n. The credential test
lists one company (Partner API key, needs `companies:read`) or one user (Company API key, needs
`users:read`).

### EmpowSec OAuth2 API (client credentials)

| Field                     | Value                                                                                               |
| ------------------------- | --------------------------------------------------------------------------------------------------- |
| API                       | **Partner API** or **Company API**, matching where the OAuth client was created                     |
| Base URL                  | `https://app.empowsec.com`                                                                          |
| Client ID / Client Secret | From the OAuth client                                                                               |
| Scope                     | Space-separated scopes, for example `companies:read seats:read`; empty for all scopes of the client |

n8n fetches the token from `/api/v1/reseller/oauth/token` or `/api/v1/company/oauth/token` and
renews it when it expires.

The node checks that the credential and the **API** setting of the node match (Partner API keys start
with `rsk_`, Company API keys with `csk_`) and stops before calling the API if they do not. API access
must be part of your plan (otherwise 403 `API_NOT_INCLUDED`).

### Scopes

Give the key or OAuth client only the scopes of the operations you use. Where the table lists two
scopes, either one is enough.

| Resource              | Operations                                                    | Scope                                                  |
| --------------------- | ------------------------------------------------------------- | ------------------------------------------------------ |
| Partner: Company      | Get, Get Many                                                 | `companies:read`                                       |
| Partner: Company      | Create, Update, Suspend, Unsuspend                            | `companies:write`                                      |
| Partner: Company      | Delete                                                        | `companies:delete`                                     |
| Partner: Seat         | Get, Get Summary                                              | `seats:read`                                           |
| Partner: Seat         | Update, Sync                                                  | `seats:write`                                          |
| Partner: User         | Get, Get Many                                                 | `users:read`                                           |
| Partner: User         | Create, Update                                                | `users:write`                                          |
| Partner: User         | Delete                                                        | `users:delete`                                         |
| Partner: Report       | all                                                           | `reports:read`                                         |
| Partner: Dead Account | Get, Get Many                                                 | `reports:read`                                         |
| Partner: Dead Account | Dismiss, Reactivate                                           | `users:write`                                          |
| Partner: Dead Account | Remove Now                                                    | `users:delete`                                         |
| Company: User         | Get, Get Many                                                 | `users:read`                                           |
| Company: User         | Create, Update                                                | `users:write`                                          |
| Company: User         | Delete                                                        | `users:delete`                                         |
| Company: User         | Get Training                                                  | `users:read` or `training:read`                        |
| Company: User         | Get Phishing Results                                          | `users:read` or `phishing:read`                        |
| Company: Report       | Get Training Report                                           | `reports:read` or `training:read`                      |
| Company: Report       | Get Phishing, SMS, Voice Report, Get Risk Scores              | `reports:read` or `phishing:read`                      |
| Company: Report       | Get Governance Report                                         | `reports:read` or `mail_security.governance:read`      |
| Company: Governance   | Get Evidence, Get Evidence Exports, Get SIEM Connector Health | `governance:read` or `mail_security.governance:read`   |
| Company: Governance   | Create Evidence Export                                        | `governance:write` or `mail_security.governance:write` |
| Company: Governance   | Get SIEM Connector, Get SIEM Connectors                       | `governance.siem:write` or `governance:read`           |
| Company: Governance   | Pause, Resume, Test SIEM Connector                            | `governance.siem:write`                                |

The full scope list is in the [API documentation](https://app.empowsec.com/docs).

## Operations

Set **API** to Partner API or Company API, then choose a resource and an operation. Each operation
calls one API operation (named in brackets, see the
[OpenAPI description](https://app.empowsec.com/docs/api/openapi.yaml)).

### Partner API

| Resource     | Operation                                                                         | API operation                                                                         |
| ------------ | --------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| Company      | Get Many (Return All or Limit; filter by search and status)                       | `GET /api/v1/reseller/companies` (`partnerListCompanies`)                             |
| Company      | Get                                                                               | `GET /api/v1/reseller/companies/{company}` (`partnerGetCompany`)                      |
| Company      | Create (name, contact email, seat limit type and limit; phone, website, industry) | `POST /api/v1/reseller/companies` (`partnerCreateCompany`)                            |
| Company      | Update (only the fields you add; an empty phone, website or industry clears it)   | `PATCH /api/v1/reseller/companies/{company}` (`partnerPatchCompany`)                  |
| Company      | Delete (only without active users)                                                | `DELETE /api/v1/reseller/companies/{company}` (`partnerDeleteCompany`)                |
| Company      | Suspend (with a reason)                                                           | `POST .../companies/{company}/suspend` (`partnerSuspendCompany`)                      |
| Company      | Unsuspend                                                                         | `POST .../companies/{company}/unsuspend` (`partnerUnsuspendCompany`)                  |
| Seat         | Get Summary                                                                       | `GET /api/v1/reseller/seats/summary` (`partnerGetSeatSummary`)                        |
| Seat         | Get                                                                               | `GET .../companies/{company}/seats` (`partnerGetCompanySeats`)                        |
| Seat         | Update (hard, soft or unlimited)                                                  | `PATCH .../companies/{company}/seats` (`partnerUpdateCompanySeats`)                   |
| Seat         | Sync (recount seats in use)                                                       | `POST .../companies/{company}/seats/sync` (`partnerSyncCompanySeats`)                 |
| User         | Get Many                                                                          | `GET .../companies/{company}/users` (`partnerListUsers`)                              |
| User         | Get                                                                               | `GET .../companies/{company}/users/{user}` (`partnerGetUser`)                         |
| User         | Create                                                                            | `POST .../companies/{company}/users` (`partnerCreateUser`)                            |
| User         | Update                                                                            | `PATCH .../companies/{company}/users/{user}` (`partnerPatchUser`)                     |
| User         | Delete                                                                            | `DELETE .../companies/{company}/users/{user}` (`partnerRemoveUser`)                   |
| Report       | Get Usage Report                                                                  | `GET /api/v1/reseller/reports/usage` (`partnerUsageReport`)                           |
| Report       | Get Training / Phishing / SMS / Voice Report (start and end date)                 | `GET /api/v1/reseller/reports/training`, `phishing`, `phishing-sms`, `phishing-voice` |
| Dead Account | Get Many (default: inactive and removal blocked)                                  | `GET /api/v1/reseller/dead-accounts` (`partnerListDeadAccounts`)                      |
| Dead Account | Get                                                                               | `GET /api/v1/reseller/dead-accounts/{lifecycle}` (`partnerGetDeadAccount`)            |
| Dead Account | Dismiss, Reactivate                                                               | `POST .../dead-accounts/{lifecycle}/dismiss`, `/reactivate`                           |
| Dead Account | Remove Now                                                                        | `DELETE .../dead-accounts/{lifecycle}/remove-now` (`partnerRemoveDeadAccountNow`)     |

Reports output one item with the whole report, or one item per company with **Split by Company**.
The usage report is a snapshot of now; it has no date range.

### Company API

| Resource   | Operation                                             | API operation                                                                                       |
| ---------- | ----------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| User       | Get Many (filter by search, role, department, active) | `GET /api/v1/company/users` (`companyListUsers`)                                                    |
| User       | Get (with or without summaries)                       | `GET /api/v1/company/users/{user}` (`companyGetUser`)                                               |
| User       | Create (optionally with an invitation e-mail)         | `POST /api/v1/company/users` (`companyCreateUser`)                                                  |
| User       | Update (deactivate with Is Active = false)            | `PUT /api/v1/company/users/{user}` (`companyUpdateUser`)                                            |
| User       | Delete                                                | `DELETE /api/v1/company/users/{user}` (`companyRemoveUser`)                                         |
| User       | Get Training                                          | `GET /api/v1/company/users/{user}/training` (`companyGetUserTraining`)                              |
| User       | Get Phishing Results                                  | `GET /api/v1/company/users/{user}/phishing` (`companyGetUserPhishing`)                              |
| Report     | Get Training / Phishing / SMS / Voice Report          | `GET /api/v1/company/reports/training`, `phishing`, `phishing-sms`, `phishing-voice`                |
| Report     | Get Risk Scores                                       | `GET /api/v1/company/reports/risk-scores` (`companyRiskScores`)                                     |
| Report     | Get Governance Report                                 | `GET /api/v1/company/reports/governance` (`companyGovernanceReport`)                                |
| Governance | Get Evidence (up to 250, newest first)                | `GET /api/v1/company/governance/evidence` (`companyListGovernanceEvidence`)                         |
| Governance | Get Evidence Exports                                  | `GET /api/v1/company/governance/evidence-exports` (`companyListEvidenceExports`)                    |
| Governance | Create Evidence Export                                | `POST /api/v1/company/governance/evidence-exports` (`companyCreateEvidenceExport`)                  |
| Governance | Get SIEM Connector Health                             | `GET /api/v1/company/governance/siem-connectors/health` (`companySiemHealth`)                       |
| Governance | Get SIEM Connectors                                   | `GET /api/v1/company/governance/siem-connectors` (`companyListSiemConnectors`)                      |
| Governance | Get SIEM Connector                                    | `GET /api/v1/company/governance/siem-connectors/{connector}` (`companyGetSiemConnector`)            |
| Governance | Pause SIEM Connector                                  | `POST /api/v1/company/governance/siem-connectors/{connector}/pause` (`companyPauseSiemConnector`)   |
| Governance | Resume SIEM Connector                                 | `POST /api/v1/company/governance/siem-connectors/{connector}/resume` (`companyResumeSiemConnector`) |
| Governance | Test SIEM Connector                                   | `POST /api/v1/company/governance/siem-connectors/{connector}/test` (`companyTestSiemConnector`)     |

A SIEM connector test always answers 200: the node outputs the result (`ok`, `status`, `error`,
`error_code` `NOT_SENT`, `NO_RESPONSE` or `HTTP_ERROR`), so use an IF node on `ok`. Pausing keeps the
waiting events; they are sent on resume.

Not in 0.1.0: bulk user import, compliance packs and control evidence, creating, changing and deleting
SIEM connectors (enter connector secrets in the EmpowSec app, not in workflows), SIEM delivery lists and
retries, and the evidence export file download.

When you create a user whose address already has an EmpowSec account, the API sends an invitation
instead (422 `INVITATION_SENT`). The node outputs that answer as the result instead of failing.

The node can be used as a tool by n8n AI agents (`usableAsTool`).

## Example workflows

**New client from your PSA or CRM.** Webhook (or PSA trigger) > EmpowSec: Partner API, Company,
Create (name, contact e-mail, seats) > EmpowSec: Partner API, User, Create (the client's first admin
with role Company Admin, Company ID `{{$json.id}}`).

**Monthly seat true-up.** Schedule Trigger (first of the month) > EmpowSec: Partner API, Report, Get
Usage Report, Split by Company > Spreadsheet File or your PSA node to add billable lines from
`seats.used` and `seats.limit`.

**Contract change.** PSA webhook > EmpowSec: Partner API, Seat, Update (`seat_limit` from the contract).

**Offboarding.** HR system or identity provider > EmpowSec: Company API, User, Get Many (search by
e-mail) > EmpowSec: Company API, User, Update (Is Active = false).

**Weekly governance evidence to a ticket or chat.** Schedule Trigger > EmpowSec: Company API,
Governance, Get SIEM Connector Health > IF `delivery_state` is not `healthy` > Slack or e-mail.

**Pause the SIEM feed during maintenance.** Schedule Trigger (start of the SIEM maintenance window) >
EmpowSec: Company API, Governance, Pause SIEM Connector; a second Schedule Trigger at the end of the
window > Resume SIEM Connector > Test SIEM Connector > IF `ok` is false > Slack or e-mail. Events
recorded during the pause are not sent to the connector; events that were already waiting are.

## Errors, retries and rate limits

- The API allows **60 requests a minute** per credential. On 429 the node waits for `Retry-After`
  (at most 60 seconds) and retries up to two times; GET, PUT, PATCH and DELETE are also retried on
  5xx answers. POST requests are not retried after a server error, so nothing is created twice.
- **Return All** pages through the results 100 at a time. For large lists, use a limit or the
  filters.
- Errors show the API message, the error code, the HTTP status and, for 422 answers, the fields that
  were refused. With **Continue On Fail** (Settings > On Error) the node outputs
  `{ "error": "..." }` for the item and goes on.
- Requests use TLS (the base URL must be `https://`; `http://localhost` only for local tests) and a
  30-second timeout. The node never logs the key.

## Troubleshooting

| Symptom                                                                         | Cause and fix                                                                                                                                   |
| ------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| "The credential is for the Company API, but the node is set to the Partner API" | Set **API** to match the credential, or use another credential.                                                                                 |
| 401 `UNAUTHORIZED`                                                              | The key is wrong, revoked or expired, or the OAuth client is inactive. A Partner key does not work on Company API URLs and the other way round. |
| 403 "Missing required scope: ..."                                               | Add the scope named in the message to the key or OAuth client (see [Scopes](#scopes)).                                                          |
| 403 `API_NOT_INCLUDED`                                                          | API access is not part of your plan.                                                                                                            |
| 403 "Company is suspended."                                                     | Unsuspend the company first.                                                                                                                    |
| 429 `TOO_MANY_REQUESTS`                                                         | More than 60 requests a minute. Add a Wait node or a batch size to loops, or spread the workflow over time.                                     |
| 422 `INSUFFICIENT_SEATS`                                                        | Your seat pool is too small; Seat > Get Summary shows what is free.                                                                             |
| 422 `SEAT_LIMIT_REACHED`                                                        | The company has no free seat for another active user.                                                                                           |
| Credential test fails with 403                                                  | The test needs `companies:read` (Partner API key) or `users:read` (Company API key); the node itself works without them.                        |

API documentation: <https://app.empowsec.com/docs>. OpenAPI description:
<https://app.empowsec.com/docs/api/openapi.yaml>.

## Development

Node.js 22 or newer (n8n's build tools no longer support Node.js 20).

```bash
cd n8n
npm ci
npm run lint        # n8n-node lint (strict, n8n Cloud rules)
npm run build       # TypeScript to dist/
npm run typecheck   # sources and tests
npm test            # vitest, offline
npm run dev         # starts a local n8n with the node loaded
```

Tests mock n8n's request helper and never call the API. `test/parity.test.mts` checks every
operation against `../spec/empowsec-api.yaml`: method, path, query parameters and body fields, and
that every Partner and Company operation of the spec is either offered or listed as left out. Tests
use the `.mts` extension so `n8n-node lint`, whose configuration must stay unchanged in strict mode,
checks only the published sources.

## Publishing

Maintainers publish from GitHub Actions with npm provenance (n8n requires this for community
nodes); see `.github/workflows/publish-n8n.yml` in the repository root. The package is then
submitted for verification in the n8n Creator Portal (see
[Submit community nodes](https://docs.n8n.io/integrations/creating-nodes/deploy/submit-community-nodes/)).

## License

[MIT](LICENSE). Copyright (c) 2026 EmpowSec Corporation. Use of the EmpowSec API is governed by the
[EmpowSec Terms of Service](https://www.empowsec.com/en/terms).
