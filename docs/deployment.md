# Production deployment and credential rotation

`pyrfc-mcp` is designed to run as a local stdio MCP server. The MCP client
starts one process, communicates through standard input/output, and supplies
configuration through the process environment. This keeps the package away
from an unauthenticated network listener and is the recommended deployment
shape for the current release.

Real SAP access depends on the archived PyRFC connector and the proprietary
SAP NW RFC SDK. Read the compatibility warning in [setup.md](setup.md) and
validate the exact Python, SDK, SAP kernel, and operating-system combination
you intend to operate.

## Before deployment

1. Create a dedicated, non-dialog SAP service account. Do not reuse a human
   administrator account.
2. Grant only the `S_RFC`, `S_TABU_DIS`, and `S_TABU_NAM` permissions required
   by the explicit function allowlist. The Python policy is defense in depth,
   not a replacement for SAP authorization.
3. Keep `RFC_MCP_POLICY_MODE=read_only` unless a reviewed workflow genuinely
   requires writes. Name each permitted write function explicitly.
4. Set conservative result, pool, transaction, and health timeouts. Start from
   `.env.example` and reduce limits for the real workload where possible.
5. Run the package tests and both preflight levels before connecting an MCP
   client:

   ```console
   rfc-mcp doctor
   rfc-mcp doctor --connect
   ```

The first command validates configuration and native dependencies without a
network call. The second performs a live RFC ping. Both redact credentials and
connection values.

## Store secrets outside the repository

Pass SAP credentials through the process environment from the operating
system's secret store or your deployment platform. Never put credentials in:

- MCP tool arguments or checked-in MCP client configuration;
- container images, shell history, screenshots, issue reports, or CI logs;
- committed `.env` files.

An untracked `.env` file is convenient for a single-user development machine,
but it is not a production secret manager. If one is temporarily unavoidable,
restrict it to the service identity at the filesystem level and keep backups
under the same access controls.

The server logs policy decisions and function names, not connection secrets.
Keep application logs access-controlled anyway because business function
names and operational timing can still be sensitive.

The RFC boundary also emits OpenTelemetry API spans when the host application
configures an OpenTelemetry SDK/exporter. No exporter is enabled by this
package. Spans contain the operation, RFC function name, read/write mode,
transaction action, and stable error type only. They never contain call
parameters, response values, transaction IDs, SAP addresses, usernames,
credentials, or exception messages.

## MCP client configuration

Use the repository's `.mcp.json.example` as a shape reference, but inject
secret values at process launch rather than writing them into that file. Point
the client at the installed `rfc-mcp` executable and reconnect the client after
changing environment values; a running process does not reload secrets.

The package does not currently claim a production-ready remote HTTP mode. If
you place it behind a network transport, you own MCP authorization, TLS,
tenant isolation, request limits, audit retention, and denial-of-service
controls. A reverse proxy alone does not supply SAP-aware authorization.

## Credential rotation runbook

Use overlapping credentials so validation happens before the old credential
is revoked:

1. Create or rotate to a new secret in SAP without disabling the currently
   working credential.
2. Update the deployment secret store. Do not print or paste the value into a
   command line or diagnostic ticket.
3. Stop or disconnect the MCP client so the old server process exits and its
   connection pool closes.
4. Start a fresh process with the new environment and run
   `rfc-mcp doctor --connect` under the same service identity.
5. Call `sap_rfc_health` from the MCP client and confirm `status=healthy`.
6. Exercise one explicitly allowlisted, read-only RFC and verify the audit log.
7. Revoke the old SAP credential, then repeat the live doctor and health
   checks.

If validation fails, stop the new process, restore the previous secret from
the secret manager, and reconnect the client. Do not broaden SAP permissions
or disable the package policy to make a rotation pass. Diagnose the stable
failure category (`authentication`, `communication`, `timeout`, or
`dependency`) and involve SAP Basis when the problem is upstream.

## Release and incident checks

After upgrading the package, repeat these checks before enabling normal agent
traffic:

```console
rfc-mcp doctor
rfc-mcp doctor --connect
python -m pytest
```

During an incident, switch the SAP account off or remove its SAP
authorizations first if you need an immediate hard stop. Stopping the MCP
process prevents new calls from that instance but does not replace revocation
at the actual authorization boundary.
