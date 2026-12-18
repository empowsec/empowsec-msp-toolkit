# empowsec-msp: command line tools for EmpowSec partners

`empowsec-msp` is a command line tool for MSPs, resellers and other partners who manage client
companies on [EmpowSec](https://empowsec.com) (security awareness training, phishing simulation and
mail security). It works with the EmpowSec **Partner API** and covers the jobs partners repeat every
month:

- **Onboard a client** in one command: company, seat allocation and first admin users. Safe to run
  again; `--dry-run` shows what would happen.
- **Reconcile seats with your PSA**: compare the contracted seats from a CSV export of ConnectWise
  PSA, Autotask, HaloPSA or any other PSA with the EmpowSec seat allocations, and apply the PSA figures.
- **Export usage for billing**: one line per client company with seats, optional active users, and
  your PSA product codes, as CSV or JSON.
- **Portfolio reports**: training, phishing, SMS and voice results per client company.
- **Dead accounts**: list addresses that keep bouncing, and reactivate, dismiss or remove them.

It is built on the [`empowsec`](https://github.com/empowsec/empowsec-python) Python client and calls
only operations of the published [OpenAPI description](https://app.empowsec.com/docs/api/openapi.yaml).
Nothing is sent anywhere else, and there is no telemetry.

## Contents

- [Install](#install)
- [Credentials and scopes](#credentials-and-scopes)
- [Quick start](#quick-start)
- [Commands](#commands)
- [Onboarding clients](#onboarding-clients)
- [Seat reconciliation with your PSA](#seat-reconciliation-with-your-psa)
- [Usage export for billing](#usage-export-for-billing)
- [The mapping file](#the-mapping-file)
- [Profiles and configuration](#profiles-and-configuration)
- [Output formats](#output-formats)
- [Exit codes](#exit-codes)
- [Troubleshooting](#troubleshooting)
- [Development](#development)

## Install

Python 3.10 or newer. [pipx](https://pipx.pypa.io/) installs the tool in its own environment:

```bash
pipx install empowsec-msp
```

Until the packages are on PyPI, install from GitHub (the client library first, then the tool):

```bash
pipx install \
  --preinstall "git+https://github.com/empowsec/empowsec-python@v0.1.0" \
  "git+https://github.com/empowsec/empowsec-msp-toolkit@cli-v0.1.0#subdirectory=cli"
```

(`--preinstall` needs pipx 1.5 or newer.)

or in a virtual environment:

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install "empowsec @ git+https://github.com/empowsec/empowsec-python@v0.1.0"
pip install "empowsec-msp @ git+https://github.com/empowsec/empowsec-msp-toolkit@cli-v0.1.0#subdirectory=cli"
```

Optional OS keyring support (Windows Credential Manager, macOS Keychain, Secret Service):
`pipx inject empowsec-msp keyring` or `pip install "empowsec-msp[keyring]"`.

## Credentials and scopes

The tool needs a **Partner API key** (`rsk_...`) or a **partner OAuth client** (client ID and secret).
A Partner Admin creates them in the partner portal under **API Access**. Keys and secrets are shown
once; keep them in an environment variable, a secret store or the OS keyring, never in files or
scripts. API access must be part of your partner plan (otherwise 403 `API_NOT_INCLUDED`).

Give the credential only the scopes of the commands you use:

| Command | Scopes |
|---|---|
| `empowsec-msp companies list` | `companies:read` |
| `empowsec-msp companies show` | `companies:read` |
| `empowsec-msp companies create` | `companies:write` |
| `empowsec-msp companies update` | `companies:read` `companies:write` |
| `empowsec-msp companies suspend` | `companies:read` `companies:write` |
| `empowsec-msp companies unsuspend` | `companies:read` `companies:write` |
| `empowsec-msp onboard` | `companies:read` `companies:write` `seats:write` `users:read` `users:write` |
| `empowsec-msp seats show` | `companies:read` `reports:read` `seats:read` |
| `empowsec-msp seats set` | `companies:read` `seats:read` `seats:write` |
| `empowsec-msp seats sync` | `companies:read` `seats:write` |
| `empowsec-msp seats reconcile` | `companies:read` `seats:write` |
| `empowsec-msp usage export` | `reports:read` `users:read` |
| `empowsec-msp reports training` | `companies:read` `reports:read` |
| `empowsec-msp reports phishing` | `companies:read` `reports:read` |
| `empowsec-msp reports sms` | `companies:read` `reports:read` |
| `empowsec-msp reports voice` | `companies:read` `reports:read` |
| `empowsec-msp dead-accounts list` | `companies:read` `reports:read` |
| `empowsec-msp dead-accounts show` | `reports:read` |
| `empowsec-msp dead-accounts reactivate` | `users:write` |
| `empowsec-msp dead-accounts dismiss` | `users:write` |
| `empowsec-msp dead-accounts remove` | `users:delete` |

`companies:read` is only needed where you give a company by name instead of its ID, and by
`reports` to add company names. `users:read` is only needed by `usage export --active-users`;
`seats:write` by `seats reconcile --apply`. A read-only reporting key needs
`companies:read seats:read reports:read`. `*` grants every Partner API scope.

## Quick start

```bash
export EMPOWSEC_API_KEY="rsk_..."        # PowerShell: $env:EMPOWSEC_API_KEY = "rsk_..."

empowsec-msp companies list
empowsec-msp seats show                  # your seat pool
empowsec-msp seats show --per-company
empowsec-msp reports phishing --start 2026-09-01 --end 2026-11-30 --format csv > phishing.csv
empowsec-msp usage export --month 2026-11 --mapping mapping.yaml --out usage-2026-11.csv
```

A company can be given by ID (`101`, `id:101`) or by its exact name (`"Acme Example Ltd"`, case and
repeated spaces ignored; `name:2024` for a name that is a number).

## Commands

| Command | What it does |
|---|---|
| `companies list [--search TEXT] [--status STATUS]` | Every company (all pages) with seat limit and use. |
| `companies show COMPANY` | One company with contact, user count and suspension details. |
| `companies create --name --contact-email --seat-limit-type hard\|soft\|unlimited [--seat-limit N] [--phone] [--website] [--industry]` | Create a company. |
| `companies update COMPANY [--name] [--contact-email] [--phone] [--website] [--industry] [--seat-limit-type] [--seat-limit]` | Change only the given fields (`--phone ""` clears the phone). |
| `companies suspend COMPANY --reason TEXT` / `companies unsuspend COMPANY` | Suspend, or lift a suspension your account set. |
| `onboard ...` | Company + seats + first admins in one step, idempotent. See below. |
| `seats show [COMPANY \| --per-company]` | Seat pool summary, one company, or every company. |
| `seats set COMPANY --limit N [--type hard\|soft\|unlimited] [--dry-run]` | Change an allocation (keeps the type unless `--type`). |
| `seats sync COMPANY \| --all` | Recount the seats in use. |
| `seats reconcile --from psa.csv [--mapping FILE] [--apply]` | Compare with your PSA. See below. |
| `usage export [--month YYYY-MM] [--mapping FILE] [--active-users] [--out FILE]` | Billing lines. See below. |
| `reports training\|phishing\|sms\|voice [--company C ...] [--start] [--end] [--summary]` | Results per company (default range: the last three months). |
| `dead-accounts list [--company C] [--status S] [--email TEXT]` | Dead-account lifecycles (default: inactive and removal-blocked). |
| `dead-accounts show ID` | One lifecycle with recent evidence. |
| `dead-accounts reactivate ID ...` / `dismiss ID ...` | Reset to active / mark as false positive. |
| `dead-accounts remove ID ... --confirm` | Remove the users from their companies now. Without `--confirm` nothing happens. |
| `profile list\|show\|add\|remove\|set-secret\|path` | Manage profiles. |

Every command has `--help`.

## Onboarding clients

From flags:

```bash
empowsec-msp onboard --name "Acme Example Ltd" --contact-email it@acme.example.com \
  --seat-limit-type hard --seats 50 \
  --admin-name "Jane Example" --admin-email jane.example@acme.example.com --dry-run
```

or from a YAML file with one client or many ([example](examples/clients.yaml)):

```yaml
clients:
  - name: Acme Example Ltd
    contact_email: it@acme.example.com
    seat_limit_type: hard      # hard | soft | unlimited (default hard)
    seats: 50
    industry: Manufacturing    # optional: phone, website, industry
    admins:
      - name: Jane Example
        email: jane.example@acme.example.com
```

```bash
empowsec-msp onboard --file clients.yaml --dry-run    # read only: what would be done
empowsec-msp onboard --file clients.yaml
```

For each client the tool:

1. looks for a company with the same name; creates it only when there is none,
2. sets the seat allocation if it differs from the file (other company fields are not changed),
3. adds each admin as `Company Admin` unless the address is already a member (a member with another
   role is reported, not changed). An address that already has an EmpowSec account gets an
   invitation instead and joins once it is accepted (`invited`).

Passwords never go in the file. New admins get the password from the environment variable you name
with `--admin-password-env`, or a random password that is not shown (`--show-password` prints it to
standard error); they then set their own with **Forgot password** on the sign-in page, or sign in
with single sign-on. The result table has one row per step with `created`, `exists`, `updated`,
`unchanged`, `invited`, `would ...` or `failed`; the exit code is 9 when a step failed.

## Seat reconciliation with your PSA

Export the contracted seats per client from your PSA as CSV (guides:
[ConnectWise PSA](../docs/psa/connectwise-psa.md), [Autotask](../docs/psa/autotask.md),
[HaloPSA](../docs/psa/halopsa.md)), then:

```bash
empowsec-msp seats reconcile --from psa-seats.csv                 # print the differences
empowsec-msp seats reconcile --from psa-seats.csv --apply         # set EmpowSec limits to the PSA figures
empowsec-msp seats reconcile --from psa-seats.csv --fail-on-diff  # exit 10 on differences (monitoring)
```

The CSV needs a seats column and a client column. Columns are found by name (case and `_`/spaces
ignored) or named with options:

| Option | Detected names |
|---|---|
| `--seats-column` | seats, contracted seats, quantity, qty, licenses, licences, units |
| `--company-column` | company, company name, client, client name, customer, customer name, account, account name |
| `--psa-id-column` | psa id, account id, customer id, client id, company identifier, identifier |
| `--empowsec-id-column` | empowsec company id, empowsec id |

Rows are matched to EmpowSec companies by EmpowSec ID, then by PSA ID or PSA name from the
[mapping file](#the-mapping-file), then by exact company name. Several rows for the same client (for
example two agreement lines) are added up. Quantities such as `25.00` are accepted. Comma, semicolon
and tab delimiters and an Excel UTF-8 BOM are handled.

Each row of the result has a `status`:

| Status | Meaning | `--apply` |
|---|---|---|
| `in_sync` | The EmpowSec limit equals the PSA seats. | nothing |
| `differs` | The limits differ (`delta` = PSA - EmpowSec). | sets the limit, keeps the type (`--type` to change it) |
| `unlimited` | The company has no limit in EmpowSec. | only with `--type hard` or `--type soft` |
| `unmatched` | No EmpowSec company for this PSA client. | nothing: add it to the mapping file |
| `not_in_psa` | An EmpowSec company without a PSA row (`--ignore-unlisted` hides these). | nothing |

`over_contract` is `true` when more seats are in use than the PSA contract covers: a sign the contract
needs a true-up. A limit below the seats in use is accepted by EmpowSec as a target; with a hard limit
the company cannot add users until it is back under the limit.

## Usage export for billing

```bash
empowsec-msp usage export --month 2026-11 --mapping mapping.yaml --out usage-2026-11.csv
empowsec-msp usage export --month 2026-11 --format json --active-users
```

One line per client company:

| Column | Content |
|---|---|
| `billing_month` | The month given with `--month` (default: the current month, UTC) |
| `company_id`, `company_name`, `status` | The EmpowSec company |
| `psa_id`, `psa_name`, `agreement`, `product_code` | From the mapping file (`psa_name` defaults to the company name) |
| `quantity`, `quantity_rule` | The billable quantity and how it was chosen |
| `seat_limit_type`, `seat_limit`, `seats_used`, `utilization_percent` | From the usage report |
| `active_users` | Active members, with `--active-users` or when a rule needs it (one request per company) |
| `snapshot_at` | When the report was read (UTC) |

`quantity` follows `--quantity` or the mapping file: `seats_used` (default), `seat_limit`, `max` (the
larger of both, for soft limits with overage) or `active_users`.

**Important:** the Partner API usage report is a **snapshot of the current allocation and use**; it
has no date range. `--month` only labels the lines. Run the export at the same time every month (for
example on the 1st for the previous month, from cron or Task Scheduler) and keep the files. JSON
output also carries the pool `summary` and `true_up` of the report.

The PSA guides in [docs/psa](../docs/psa/) show how to import the CSV as billable lines. Version 0.1.0
does not call any PSA API: you import the file yourself.

## The mapping file

One YAML file connects EmpowSec companies to your PSA, for both `usage export` and `seats reconcile`
([example](examples/mapping.yaml)):

```yaml
default_product_code: EMPOWSEC-SAT        # product / service code in your PSA
quantity: seats_used                      # seats_used | seat_limit | max | active_users
skip_statuses: [suspended]                # left out of the usage export
companies:
  101:                                    # EmpowSec company ID (companies list)
    psa_id: "ACME001"                     # client / account ID in the PSA
    psa_name: "Acme Example Limited"      # client name as the PSA writes it
    product_code: EMPOWSEC-SAT-PLUS       # overrides default_product_code
    agreement: "Managed Security"         # copied to the export
    quantity: seat_limit                  # overrides quantity for this company
    skip: false                           # true leaves the company out of the export
```

Set a default mapping file per profile with `profile add NAME --mapping mapping.yaml`.

## Profiles and configuration

Without any configuration the tool uses `EMPOWSEC_API_KEY` against `https://app.empowsec.com`.
Profiles name other credentials and settings, for example one per partner account or region. The
configuration file never holds a secret: a profile names the environment variable (or keyring entry)
that does.

```bash
# API key from another variable
empowsec-msp profile add acme-eu --api-key-env ACME_EU_RSK --set-default

# OAuth client; the secret stays in an environment variable
empowsec-msp profile add reporting --auth oauth --client-id 9b3c1f52-... \
  --client-secret-env EMPOWSEC_REPORTING_SECRET --scope companies:read --scope reports:read

# Secret in the OS keyring (needs the keyring extra)
empowsec-msp profile add vault --keyring
empowsec-msp profile set-secret vault      # prompts, or reads one line from standard input

empowsec-msp --profile reporting reports training
```

| Setting | Profile option | Default | Meaning |
|---|---|---|---|
| `base_url` | `--base-url` | `https://app.empowsec.com` | API origin (https only; http for localhost) |
| `auth` | `--auth api_key\|oauth` | `api_key` | Credential type |
| `api_key_env` | `--api-key-env` | `EMPOWSEC_API_KEY` | Variable with the API key |
| `client_id` | `--client-id` | `EMPOWSEC_CLIENT_ID` | OAuth client ID |
| `client_secret_env` | `--client-secret-env` | `EMPOWSEC_CLIENT_SECRET` | Variable with the OAuth client secret |
| `scopes` | `--scope` (repeat) | all of the client | OAuth scopes to request |
| `keyring` | `--keyring` | false | Read the secret from the OS keyring (service `empowsec-msp`) |
| `output` | `--default-output` | `table` | Default output format |
| `mapping` | `--mapping` | - | Default mapping file |

| Environment variable | Meaning |
|---|---|
| `EMPOWSEC_API_KEY` | Partner API key of the default profile |
| `EMPOWSEC_CLIENT_ID`, `EMPOWSEC_CLIENT_SECRET` | OAuth client of an `oauth` profile |
| `EMPOWSEC_MSP_PROFILE` | Profile to use when `--profile` is not given |
| `EMPOWSEC_MSP_CONFIG` | Configuration file path |

The configuration file is `%APPDATA%\empowsec-msp\config.toml` on Windows and
`~/.config/empowsec-msp/config.toml` elsewhere (`empowsec-msp profile path`). The tool refuses a
configuration file that contains `api_key`, `client_secret`, `password` or `token`.

Common options, before or after the command: `-p/--profile`, `-o/--output/--format table|json|csv`,
`--base-url`, `--config`, `-v/--verbose` (logs method, path, status and request id to standard
error; credentials are never logged).

## Output formats

- `table` (default): aligned columns for people; nested fields as `seats.used`.
- `json`: the API's values unchanged (numbers, booleans, `null`).
- `csv`: for spreadsheets and PSA imports. Cells that start with `=`, `+`, `-`, `@` or a tab get a
  leading `'` so spreadsheets never run them as formulas.

Data goes to standard output; notes and errors go to standard error, so `> file.csv` stays clean.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | Unexpected error |
| 2 | Wrong command line, or `dead-accounts remove` without `--confirm` |
| 3 | Configuration: no credentials, unknown profile, unreadable or invalid file |
| 4 | 401 (credential refused) or 403 (missing scope, plan, suspended account) |
| 5 | Not found (404, or no company with that name) |
| 6 | Refused by the API (422 and other 4xx), for example `INSUFFICIENT_SEATS` |
| 7 | Still rate limited (429) after the retries |
| 8 | Server error (5xx) after the retries, or no connection |
| 9 | A batch command finished but some steps failed (see the `result` column) |
| 10 | `seats reconcile --fail-on-diff` found differences |

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `No Partner API key for profile 'default'` (3) | Set `EMPOWSEC_API_KEY`, or use a profile. |
| `This is a Company API key` (3) | `csk_` keys belong to one company. Create a Partner API key (`rsk_`) in the partner portal. |
| 401 `UNAUTHORIZED` (4) | The key is wrong, revoked or expired, or the OAuth client is inactive. |
| 403 `FORBIDDEN` "Missing required scope" (4) | Add the scope shown in the message to the key; see the scope table above. |
| 403 `API_NOT_INCLUDED` (4) | API access is not part of your partner plan. |
| 403 "Company is suspended." | Seats and users of a suspended company cannot be changed; `companies unsuspend` first. |
| 429 `TOO_MANY_REQUESTS` (7) | 60 requests a minute per credential. The tool waits for `Retry-After` and retries twice; for large portfolios run `--active-users` exports outside busy times. |
| 422 `INSUFFICIENT_SEATS` (6) | Your seat pool is too small for the allocation; `seats show` shows what is available. |
| `unmatched` rows in `seats reconcile` | Add `psa_id` or `psa_name` for the company to the mapping file. |
| Billing month looks wrong | The usage report is a snapshot of now; run the export at the end of the period. |

API documentation: <https://app.empowsec.com/docs>. OpenAPI description:
<https://app.empowsec.com/docs/api/openapi.yaml>. Error codes: <https://www.empowsec.com/docs/errors>.

## Development

```bash
cd cli
python -m venv .venv && . .venv/bin/activate
pip install "empowsec @ git+https://github.com/empowsec/empowsec-python@v0.1.0"   # or: pip install -e ../../empowsec-python
pip install -e . --group dev                                                    # pip 25.1+
pytest --cov        # offline: a mock built from ../spec/empowsec-api.yaml answers every request
ruff check . && ruff format --check .
mypy
```

`tests/test_parity.py` checks that every command calls exactly the operations listed in
`src/empowsec_msp/operations.py`, that they exist in the OpenAPI description, and that the scope
table above matches it.

## License

[MIT](LICENSE). Copyright (c) 2026 EmpowSec Corporation. Use of the EmpowSec API is governed by the
[EmpowSec Terms of Service](https://www.empowsec.com/en/terms).
