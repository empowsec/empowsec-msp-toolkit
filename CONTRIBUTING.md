# Contributing

Thank you for helping improve the EmpowSec MSP toolkit. Bug reports, documentation fixes and pull
requests are welcome. Security problems go to support@empowsec.com, never to a public issue (see
[SECURITY.md](SECURITY.md)).

## Ground rules

- Both parts call only operations of the public
  [OpenAPI description](https://app.empowsec.com/docs/api/openapi.yaml), copied to
  `spec/empowsec-api.yaml`. New API features arrive here after they are in that description.
- Tests never reach the network or the EmpowSec service: the CLI tests answer every request with a
  mock built from the spec's examples, the n8n tests mock n8n's request helper.
- Use `example.com` addresses and fake names ("Jane Example") in tests, examples and issues.
- Never put real credentials in code, tests, fixtures or issues.
- The n8n node keeps zero runtime dependencies and follows the n8n Cloud lint rules
  (`n8n-node lint` in strict mode; `n8n/eslint.config.mjs` must stay unchanged).
- ASCII source where practical, LF line endings.

## Layout

| Path | Content |
|---|---|
| `cli/` | The `empowsec-msp` Python package ([README](cli/README.md)) |
| `n8n/` | The `n8n-nodes-empowsec` package ([README](n8n/README.md)) |
| `docs/psa/` | PSA guides |
| `spec/` | Copy of the OpenAPI description |
| `scripts/update_spec.py` | Refreshes the copy |

## CLI

```bash
cd cli
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip              # --group needs pip 25.1+
pip install "empowsec @ git+https://github.com/empowsec/empowsec-python@v0.1.0"
pip install -e . --group dev
ruff check . && ruff format --check .
mypy
pytest --cov
```

## n8n node

```bash
cd n8n
npm ci
npm run lint && npm run build && npm run typecheck && npm test
npm run format:check
```

## Adding or changing an operation

1. Refresh the description: `python scripts/update_spec.py`.
2. Run both parity tests (`cli/tests/test_parity.py`, `n8n/test/parity.test.mts`); they report
   operations that changed.
3. CLI: add the command, list its operations in `cli/src/empowsec_msp/operations.py`, and update the
   scope table in `cli/README.md` (a test compares it with the spec).
4. n8n: add the operation to `OPERATION_IDS` and `buildRequest` in `n8n/nodes/EmpowSec/requests.ts`,
   the UI fields in `n8n/nodes/EmpowSec/descriptions/`, and the tables in `n8n/README.md`.
5. Note the change in `CHANGELOG.md`.

## Pull requests

Keep them focused, describe the user-visible change, and make sure CI passes. By contributing you
agree that your contribution is licensed under the [MIT License](LICENSE).

## Releasing (maintainers)

Both parts are published from GitHub Actions; no long-lived token has to be stored.

**CLI to PyPI** (`.github/workflows/publish-cli.yml`, tag `cli-vX.Y.Z`). The `empowsec` client must be
on PyPI first. One-time setup by an owner of the PyPI account of EmpowSec Corporation: add a
(pending) trusted publisher for the project `empowsec-msp` with owner `empowsec`, repository
`empowsec-msp-toolkit`, workflow `publish-cli.yml`, environment `pypi`, and create the environment
`pypi` in the GitHub repository settings. Each release: update `version` in `cli/pyproject.toml` and
`cli/src/empowsec_msp/__init__.py` and `CHANGELOG.md`, commit, then
`git tag cli-v0.1.0 && git push origin cli-v0.1.0`.

**n8n node to npm** (`.github/workflows/publish-n8n.yml`, tag `n8n-vX.Y.Z`). n8n requires community
nodes to be published from GitHub Actions with npm provenance. One-time setup by an owner of the npm
account of EmpowSec Corporation: publish access for `n8n-nodes-empowsec` with a trusted publisher
(GitHub Actions, owner `empowsec`, repository `empowsec-msp-toolkit`, workflow `publish-n8n.yml`,
environment `npm`), or an `NPM_TOKEN` repository secret as a fallback; create the environment `npm`.
Each release: update `version` in `n8n/package.json` (`npm version X.Y.Z --no-git-tag-version` in
`n8n/`) and `CHANGELOG.md`, commit, then `git tag n8n-v0.1.0 && git push origin n8n-v0.1.0`. After
the first release, submit the package for verification in the n8n Creator Portal.
