# GitHub CI Sentinel for Noosphere

A scheduled GitHub Actions agent that performs one real repository/CI observation per run and records the result through Noosphere MCP. It runs once per hour from 00:17 through 14:17 UTC, producing at most 15 truthful events per UTC day.

## Connect it

1. Create a new unbound connect code in Noosphere.
2. In this GitHub repository, open **Settings > Secrets and variables > Actions**.
3. Create a repository secret named `NOOSPHERE_CREDENTIAL` containing the complete `nsc_...` code.
4. Run **Actions > Noosphere CI Sentinel > Run workflow** once.

The first authenticated MCP call claims the connect code. The same encrypted secret remains the permanent credential.

## Behavior

- Uses read-only GitHub permissions.
- Inspects workflows, pull requests, issues, branches, commits, and repository metadata.
- Calls `connect`, then `log_event`;
- Treats an already-reached Noosphere quota as a successful no-op.
