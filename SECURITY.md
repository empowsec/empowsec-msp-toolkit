# Security policy

## Reporting a vulnerability

Please report security issues privately to **support@empowsec.com** with "Security" in the subject.
Do not open a public issue, discussion or pull request for a security problem.

Include what you found, where (file, command, node operation or version), how to reproduce it and
what an attacker could do with it. We confirm receipt within three business days and keep you
informed until the issue is resolved. Please give us reasonable time to release a fix before you
disclose the issue.

This covers the code in this repository (the `empowsec-msp` CLI and the `n8n-nodes-empowsec`
node). For issues in the EmpowSec service itself, use the same address.

## How credentials are handled

**CLI (`empowsec-msp`)**

- API keys and OAuth client secrets come from environment variables (`EMPOWSEC_API_KEY`,
  `EMPOWSEC_CLIENT_SECRET` or variables you name per profile) or the OS keyring (optional
  `keyring` extra). The configuration file never holds secrets: the tool refuses to load a profile
  with `api_key`, `client_secret`, `password` or `token` keys, and writes the file readable by the
  owner only where the OS supports it.
- Keys, secrets and tokens are never printed or logged; `--verbose` output redacts the
  `Authorization` header. Passwords for new admins come from an environment variable or are
  generated and not shown unless `--show-password` is given.
- CSV output escapes cells that spreadsheet programs would run as formulas.

**n8n node (`n8n-nodes-empowsec`)**

- Credentials are n8n credentials, stored encrypted by n8n. The node never reads environment
  variables or files and has no runtime dependencies.

**Both**

- TLS certificate verification is always on; the base URL must use `https://` (`http://` only for
  `localhost` test servers). Requests have timeouts. Retries on 429 (and 5xx for idempotent
  requests) honour `Retry-After`.
- Only EmpowSec API operations of the published OpenAPI description are called. There is no
  telemetry, and version 0.1.0 calls no PSA API.

## Supported versions

Only the latest release of each part receives fixes.
