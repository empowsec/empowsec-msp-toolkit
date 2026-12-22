# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). The CLI (`empowsec-msp`) and the n8n node
(`n8n-nodes-empowsec`) are versioned separately; both start at 0.1.0.

## [n8n 0.1.3] - 2026-12-22

### Changed

- Brand name written as empowsec (`n8n-nodes-empowsec`: node and credential display names, descriptions,
  error message prefix and package metadata; the node and credential type names are unchanged, so
  existing workflows keep working).

## [cli 0.1.1] - 2026-12-22

### Changed

- Brand name written as empowsec (`empowsec-msp`: help texts, messages and package metadata; commands,
  options and environment variables are unchanged).

## [n8n 0.1.2] - 2026-12-22

### Changed

- `n8n-nodes-empowsec`: build tooling dependency updates (`@n8n/node-cli` 1.7.3 and `n8n-workflow`
  3.7.2, the current `latest` releases) for security advisories in development dependencies. No
  change to the published node's behaviour: the built files are the same as in 0.1.1 and the
  package still has no runtime dependencies. The CLI stays at 0.1.0.

## [n8n 0.1.1] - 2026-12-18

### Changed

- `n8n-nodes-empowsec`: the README installs the node from npm, and releases are now published from
  GitHub Actions through npm trusted publishing (no stored npm token), still with provenance. No
  changes to the node itself. The CLI stays at 0.1.0.

## [0.1.0] - 2026-12-18

### Added

- `empowsec-msp` CLI for the EmpowSec Partner API (Python 3.10+, built on the `empowsec` client):
  - `companies list/show/create/update/suspend/unsuspend`, with companies given by ID or name;
  - `onboard`: company, seat allocation and first admins from flags or a YAML file, idempotent, with
    `--dry-run`;
  - `seats show/set/sync` and `seats reconcile --from psa.csv` with `--apply` and `--fail-on-diff`;
  - `usage export --month YYYY-MM` as CSV or JSON, with PSA product codes, quantity rules and an
    optional active-user count from a mapping file;
  - `reports training/phishing/sms/voice` per company;
  - `dead-accounts list/show/reactivate/dismiss/remove` (`remove` needs `--confirm`);
  - table, JSON and CSV output; profiles in a configuration file without secrets; keys from
    environment variables or the OS keyring; documented exit codes.
- `n8n-nodes-empowsec` community node for n8n: Partner API (companies, seats, users, reports, dead
  accounts) and Company API (users, reports, governance evidence, evidence exports, SIEM connectors:
  list, get, health, pause, resume, test), API key and OAuth2 client credentials, Return All
  pagination, retries on 429.
- PSA guides for ConnectWise PSA, Autotask and HaloPSA (CSV export and import; no PSA API calls).
- `spec/empowsec-api.yaml` (EmpowSec API description 1.4.0) with `scripts/update_spec.py`, and
  parity tests in both parts.

[n8n 0.1.3]: https://github.com/empowsec/empowsec-msp-toolkit/releases/tag/n8n-v0.1.3
[cli 0.1.1]: https://github.com/empowsec/empowsec-msp-toolkit/releases/tag/cli-v0.1.1
[n8n 0.1.2]: https://github.com/empowsec/empowsec-msp-toolkit/releases/tag/n8n-v0.1.2
[n8n 0.1.1]: https://github.com/empowsec/empowsec-msp-toolkit/releases/tag/n8n-v0.1.1
[0.1.0]: https://github.com/empowsec/empowsec-msp-toolkit/releases/tag/cli-v0.1.0
