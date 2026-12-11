# Tools and Scripts for Cloudflare Workers Edge Operations

## Purpose and Ground Rules

- This pack treats tooling as evidence discipline, not as a deploy shortcut. Names, flags, and config keys below describe the target project's pinned Wrangler major version; read that project's `wrangler.toml` or `wrangler.jsonc`, `package.json`, and lockfile before issuing any command, and prefer the commands documented for that major version over memory.
- Restricting rule for every Wrangler reference in this pack: only subcommands and flags named below as evidenced may be used as written, and even those must be re-checked with the pinned version's own help (for example `wrangler dev --help`, `wrangler d1 migrations apply --help`) before use. Management surfaces not evidenced below (for example rollback command names, environment selection flags, R2 bucket administration, queue administration) must be discovered from the pinned version's help and docs at the time of use, never invented from memory or copied from another CLI.
- Secrets never enter commands, logs, commits, or smoke output. Use Wrangler secrets management and platform secret stores; reference secret names only in prose.
- Every production action needs a preview counterpart first: same command shape, preview environment, then an explicit config diff, then production. A command run only in production with no preview evidence is a finding.
- Verification for this pack itself is documentation only: the compile and schema checks for the pack. Target-project smoke patterns below are patterns to adapt, not evidence that any real Worker was deployed here.

## Local Development: wrangler dev

- Start the local runtime with `wrangler dev` from the project root so bindings (KV, D1, Queues, Durable Objects, service bindings, vars) resolve from the project config exactly as in production shape.
- Prefer the local emulation for unit-style iteration, and add `--remote` only when a binding genuinely requires the live resource (for example a preview D1 or KV namespace), stating which binding forced remote mode and what data it can touch.
- Confirm which named environment (if any) the pinned Wrangler version selects by default from the project config, using that version's evidenced help, instead of relying on whichever top-level config the tool defaults to. Do not assume an environment flag name from another version or CLI.
- Drive local checks with explicit HTTP requests against the local dev URL: exercise the happy path, one validation failure, one downstream-failure path, and one method-not-allowed path. Record status, key headers, and body shape per request.
- If local dev and preview disagree, trust preview: local emulation can differ on limits, binding semantics, and runtime APIs. Escalate the divergence as a finding instead of papering over it with a local-only stub.

## Type Generation: wrangler types

- Run `wrangler types` after any config change that adds, removes, or renames a binding or variable, and commit the generated types file so CI and editors agree with the deployed config.
- Treat a types diff with no matching config diff (or the reverse) as drift: regenerate, review the diff line by line, and only then proceed to test or deploy.
- Never hand-edit generated binding types to silence a type error. Fix the config or the handler signature so the generated types and the code converge.

## Deploy and Rollback Discipline

- Deploy with the project's pinned Wrangler via the evidenced `wrangler deploy` subcommand, preview first and production second, selecting the environment only by a mechanism evidenced in that version's help. Capture the deployment identifier and version output Wrangler reports. A `wrangler deploy --dry-run` compiles without deploying and may be used as a preflight, never as evidence of a live deploy.
- Before production deploy, diff preview against production config (next section) and run the smoke pattern against preview. Deploy only when both are clean.
- Keep rollback concrete: know the previous version identifier, know the rollback command form for the pinned Wrangler major version, and state the trigger (smoke failure, error-rate spike in Workers Logs) before deploying. A rollback that has never been identified in advance does not exist.
- Gradual or percentage-based rollout, when the project uses it, shifts traffic in stages with a smoke check and a log check between stages. Never jump straight to full production traffic on a change touching auth, billing, cache keys, or queue consumers.
- After deploy, confirm the new version is the one serving: check the reported version, hit a health or version route if the project exposes one, and watch initial Workers Logs for the new version tag.

## Live Logs and Traces Triage: wrangler tail, Workers Logs, Traces

- Stream live production or preview logs with the evidenced `wrangler tail [WORKER]` subcommand during deploys and incidents, using only filters the pinned version's help evidences (for example a named Worker and a status filter where supported). Bound the session by time and question; an unbounded tail is noise collection, not triage.
- Workers Logs (the observability view in the dashboard/API) is the durable record: search by route, status, exception, and version. Triage order: confirm which version served the failing requests, then classify by exception type and route, then correlate with the deploy timeline.
- Traces (when tracing is enabled for the Worker) answer the latency question logs cannot: which span (fetch, KV, D1 query, queue send, Durable Object call) consumed the time budget. Use traces to separate edge-side cost from downstream cost before tuning timeouts.
- Structured logging pays off here: log route, outcome class, binding used, and a correlation identifier at decision points (cache hit or miss, shed or admit, dedup hit or miss). Never log request bodies, tokens, or secret values.
- For every incident claim, state the evidence triplet: log query or tail filter used, time window, and count or exemplar line observed. "Errors went up" without a window and a filter is anecdote.

## Secrets and KV Administration (Evidenced Forms Only)

- Secret values are managed with the evidenced `wrangler secret put <KEY>`, `wrangler secret list`, and `wrangler secret delete <KEY>` forms (interactive prompting for the value; never pass a secret value as a committed argument, log line, or ticket). Creating a secret deploys a new Worker version, so record that version in the deploy timeline. Diff secrets by name presence only.
- KV administration, when genuinely needed for a preview-safe inspection, uses the evidenced singular-resource forms `wrangler kv namespace create <NAMESPACE>`, `wrangler kv namespace list`, `wrangler kv key put <KEY> [VALUE]`, `wrangler kv key get <KEY>`, and `wrangler kv bulk put <FILENAME>`. Do not use the deprecated colon forms. Never copy a secret value into KV for convenience (see layer 01, section 5).

## D1 Migration Checks

- Migrations are files plus an apply step; both must be reviewed. List pending migrations with the evidenced `wrangler d1 migrations list <DATABASE>` before deploying code that depends on the new schema, using the `--local`, `--remote`, or `--preview` selector only where the pinned version's help evidences it for that target.
- Apply migrations with the evidenced `wrangler d1 migrations apply <DATABASE>` to a local or preview D1 first, then run the affected queries against preview data shape. Create new migrations with `wrangler d1 migrations create <DATABASE> <MESSAGE>` and run ad hoc SQL only through the evidenced `wrangler d1 execute <DATABASE>` with its required `--command` or `--file` selector. Confirm the migration is forward-only or state its rollback explicitly; never assume a down path exists.
- Check, per migration: table and index changes, whether the statement is compatible with code still running on the previous version during rollout, row-count impact on large tables, and whether the migration needs a backfill pass separate from the deploy.
- After applying to production D1, verify with a read-only probe query shape (describe table, sample keys, count) rather than a mutating test row. Record the migration name and the environment it was applied to.
- A code deploy that references a column, table, or index must never precede the migration that creates it in the same environment. Order is: migrate preview, verify, migrate production, verify, deploy code.

## Preview Versus Production Config Diffing

- Diff the effective config per environment before promotion: entry point, compatibility date, vars (names and non-secret values), KV namespace identifiers, D1 database identifiers, queue names, Durable Object class bindings and migrations, service binding targets, limits-relevant settings, routes and custom domains.
- The common failure is identifier drift: preview reads preview KV while production accidentally binds the preview namespace (or vice versa). Diff identifiers explicitly; a name-only comparison misses this.
- Secrets are compared by name presence only, never by value, in any diff output or ticket.
- Any diff that is not explained by the intended change blocks promotion. Write the explanation next to each diff hunk (intended change, or finding to fix in config, not in code).

## Smoke-Check Curl Patterns (Documentation Only)

Adapt these shapes to the target project's routes; replace bracketed placeholders and never embed real tokens in a committed script.

- Health/version probe: request the project's health or version route with a plain GET, then assert status, content type, and that the reported version matches the deployed version.
- Happy path: request a representative read route with deterministic test parameters; assert status, required JSON keys, and cache headers where the route sets them.
- Validation path: send a malformed request (wrong content type, missing required field, oversized body); assert the fast explicit error status and that no downstream effect (queue message, D1 row, Durable Object mutation) was created.
- Auth boundary: repeat a protected route without credentials and with a deliberately invalid credential; assert rejection before any binding write. Use only test credentials issued for preview.
- Cache behaviour: request the same cacheable URL twice and confirm the second response carries the documented cache status header; then vary a query or header dimension that must bust or partition the cache and confirm it does not return the first response.
- Queue path (preview only for side effects): trigger the enqueue route with a test payload carrying a unique test identifier, then confirm in preview logs that the consumer logged acceptance with that identifier exactly once.
- Timing wrapper: wrap smoke requests with a shell timing form (for example a curl write-out of time_total) and compare against the budget the pack's rules declare, rather than eyeballing dashboard latency.

## Evidence Receipt for an Edge Change

Report exactly these fields, with real observed values only:

- Commands actually run (verbatim), each with its exact exit code, including the pack and validate commands for this pack.
- Files edited (exact paths), confined to the owned scope, plus the compiled INCODA hash reported by the tool.
- Preview versus production config diff summary, with any unexplained hunk stated as a finding.
- Smoke results per pattern above: route, status observed, and the assertion that passed or failed.
- Workers Logs or tail evidence for any production claim: filter, window, and count.
- `Deviations:` field stating any deviation explicitly, or stating none.
