# EmpowSec MSP toolkit

Open-source tools for MSPs, resellers and other partners who manage client companies on
[EmpowSec](https://empowsec.com) (security awareness training, phishing simulation and mail security)
through the **EmpowSec Partner API**:

| Part | What it is | For |
|---|---|---|
| [`cli/`](cli/README.md) | **`empowsec-msp`**, a command line tool (Python 3.10+) | Onboarding clients, seat reconciliation with your PSA, usage export for billing, portfolio reports, dead accounts |
| [`n8n/`](n8n/README.md) | **`n8n-nodes-empowsec`**, an n8n community node | Workflows with the Partner API and the Company API: companies, seats, users, reports, governance evidence |
| [`docs/psa/`](docs/psa/README.md) | Guides for ConnectWise PSA, Autotask and HaloPSA | Moving seat counts and billable usage between your PSA and EmpowSec with CSV files |

Both parts call only operations of the published
[OpenAPI description](https://app.empowsec.com/docs/api/openapi.yaml) (a copy is in
[`spec/`](spec/empowsec-api.yaml)). They send nothing anywhere else and have no telemetry. Version
0.1.0 calls no PSA API: the PSA workflows use CSV files you export and import yourself.

## Install

**CLI.** Until the packages are on PyPI, install from GitHub with [pipx](https://pipx.pypa.io/)
1.5 or newer:

```bash
pipx install \
  --preinstall "git+https://github.com/empowsec/empowsec-python@v0.1.0" \
  "git+https://github.com/empowsec/empowsec-msp-toolkit@cli-v0.1.0#subdirectory=cli"
```

Once published: `pipx install empowsec-msp`. Details and other ways:
[cli/README.md](cli/README.md#install).

**n8n node.** In self-hosted n8n: **Settings > Community Nodes > Install** and enter
`n8n-nodes-empowsec` (once it is on npm). Until then, build it from this repository:
[n8n/README.md](n8n/README.md#install).

## Authentication and scopes

| API | Credential | Where to create it |
|---|---|---|
| Partner API (`/api/v1/reseller/...`) | Partner API key (`rsk_...`) or partner OAuth client | Partner portal, **API Access** (Partner Admin) |
| Company API (`/api/v1/company/...`, n8n node only) | Company API key (`csk_...`) or company OAuth client | Company settings, **API** page (Company Admin) |

Keys and client secrets are shown once. Keep them in environment variables, a secret store, the OS
keyring (CLI) or n8n credentials (node), never in files or scripts. Give each credential only the
scopes it needs: the scope tables are in [cli/README.md](cli/README.md#credentials-and-scopes) and
[n8n/README.md](n8n/README.md#scopes). API access must be part of your EmpowSec plan.

## Quick start (CLI)

```bash
export EMPOWSEC_API_KEY="rsk_..."                 # PowerShell: $env:EMPOWSEC_API_KEY = "rsk_..."

empowsec-msp companies list
empowsec-msp onboard --name "Acme Example Ltd" --contact-email it@acme.example.com \
  --seats 50 --admin-name "Jane Example" --admin-email jane.example@acme.example.com --dry-run
empowsec-msp seats reconcile --from psa-seats.csv --mapping mapping.yaml
empowsec-msp usage export --month 2026-11 --mapping mapping.yaml --out usage-2026-11.csv
empowsec-msp reports phishing --company "Acme Example Ltd" -o json
```

Examples: [clients.yaml](cli/examples/clients.yaml), [mapping.yaml](cli/examples/mapping.yaml),
[psa-seats.csv](cli/examples/psa-seats.csv).

## Quick start (n8n)

1. Add an **EmpowSec API** credential with your Partner API key.
2. Add the **EmpowSec** node, set **API** to *Partner API*, **Resource** to *Company* and
   **Operation** to *Get Many*, and turn on **Return All**.
3. Run it: one item per client company. See [example workflows](n8n/README.md#example-workflows).

## Configuration

| Setting | CLI | n8n node |
|---|---|---|
| API key | `EMPOWSEC_API_KEY` (or a variable named per profile, or the OS keyring) | EmpowSec API credential |
| OAuth client | `--client-id` per profile, secret in `EMPOWSEC_CLIENT_SECRET` or the keyring | EmpowSec OAuth2 API credential |
| Base URL | `--base-url` or profile `base_url` (default `https://app.empowsec.com`) | Credential field Base URL |
| Profiles | `EMPOWSEC_MSP_PROFILE`, `-p/--profile`, file from `EMPOWSEC_MSP_CONFIG` | One credential per account |
| Output | `-o table`, `json` or `csv` | n8n items |

## Troubleshooting

| Answer | Meaning | What to do |
|---|---|---|
| 401 `UNAUTHORIZED` | The key is wrong, revoked or expired, the OAuth client is inactive, or the key belongs to the other API | Check the key; Partner API keys start with `rsk_`, Company API keys with `csk_` |
| 403 `FORBIDDEN` "Missing required scope: ..." | The credential lacks the scope | Add the scope named in the message |
| 403 `API_NOT_INCLUDED` | API access is not part of the plan | Contact EmpowSec |
| 429 `TOO_MANY_REQUESTS` | More than 60 requests a minute per credential | Both tools wait for `Retry-After` and retry twice; spread large jobs over time |
| 422 | The API refused the input; the message and field errors say why | Fix the input; the error code is shown |

More in [cli/README.md](cli/README.md#troubleshooting) and
[n8n/README.md](n8n/README.md#troubleshooting).

## Links

- API documentation: <https://app.empowsec.com/docs>
- OpenAPI description: <https://app.empowsec.com/docs/api/openapi.yaml>
- Python client used by the CLI: <https://github.com/empowsec/empowsec-python>

## Development

```bash
python scripts/update_spec.py --check     # is spec/empowsec-api.yaml current?
cd cli && pytest --cov                    # see CONTRIBUTING.md for the setup
cd n8n && npm ci && npm run lint && npm run build && npm test
```

All tests run offline and never call the EmpowSec service. See [CONTRIBUTING.md](CONTRIBUTING.md).
Security issues: [SECURITY.md](SECURITY.md), privately to support@empowsec.com.

## License

[MIT](LICENSE). Copyright (c) 2026 EmpowSec Corporation. Use of the EmpowSec API is governed by the
[EmpowSec Terms of Service](https://www.empowsec.com/en/terms).
