# Layer 3: Exact Commands, Zero Trust Tools and Verification Workflow (Zero Trust Security Hardening)

## IncodaFab Compile, Validate and Test Workflow

Discover the exact syntax first, then use the `pack` subcommand as the compile step. There is no `compile` subcommand in this tool; `pack` is the canonical compile operation and it fixes manifest hashes and token estimates.

```bash
python3 tools/incodafab.py --help
python3 tools/incodafab.py pack --help
python3 tools/incodafab.py pack --slug zero-trust-security-hardening
python3 tools/incodafab.py pack --slug zero-trust-security-hardening
python3 tools/incodafab.py validate
python3 -m unittest discover -s tests -p test_zero_trust_security_hardening_pack.py
```

- The first `pack` run compiles `layers/00-persona.md` through `layers/04-exemplars.md` into `INCODA.md` and fixes manifest hashes and token estimates. Never handwrite `INCODA.md`, `manifest.json`, or `CATALOG.json`; manual edits diverge from the canonical recompile and fail validation.
- Run `pack` a second time unchanged and confirm byte stability: the compiled `INCODA.md` and manifest hashes must be identical after the second run. Keep the `standard` tier within its `8000` token ceiling.
- Run `validate` after packing and require exit code `0`, then run the contract test exactly as shown above with `python3 -m unittest` and require exit code `0`. These `python3` commands are the only runners required for pack verification.
- If validation or the contract test fails, fix the exact named layer, bench file, or manifest field, then re-run `pack`, the second stability `pack`, `validate`, and the contract test in that order. A fourth identical retry on unchanged source is forbidden: diagnose the real failure instead.
- Before compiling, scan new text: no U+2014 em dashes, no absolute host paths, no dates, timestamps, UUIDs, or placeholder text.

## Identity Verification Checks (guidance)

- Validate every OIDC token on every request: issuer, signature, audience, expiry, subject, and scope. An expired, unsigned, or wrong-audience token is denied even on an internal or VPN path; network source grants nothing.
- Verify the human with phishing-resistant MFA plus valid OIDC claims, and re-evaluate posture per session and per privileged action, not only at first login.
- Verify the workload with a valid short-lived OIDC token carrying the correct audience and scope for the named flow. Never widen a network rule to compensate for a token fault; fix the credential instead.
- Check device posture before sensitive actions: managed status, disk encryption, endpoint health, and patch level. Unmanaged, unencrypted, unpatched, or unknown-posture devices are denied sensitive actions, stepped up, or quarantined per policy.

## mTLS and Certificate Hygiene (guidance)

```bash
openssl x509 -in cert.pem -noout -subject -issuer -dates -ext subjectAltName
openssl verify -CAfile ca.pem cert.pem
curl --cert cert.pem --key key.pem --cacert ca.pem https://service.example/health
```

Guidance: service-to-service and workload-to-workload calls must use mutually authenticated TLS with a validated chain bound to the calling workload identity, inside its validity window, with modern cipher suites and automatic rotation before expiry. Inspect the subjectAltName binding rather than trusting a certificate that merely parses. Plaintext calls and server-only TLS on a service call are findings to deny and raise, not conveniences to allow. Confirm every certificate is short-lived, auto-renewed before expiry, and monitored per workload identity.

## Policy Tests With Allow and Deny Cases (guidance)

- Author authorization and segmentation policy as code in version control; change it by reviewed diff, deploy staged with rollback, and pass tests before promotion.
- Require allow cases for the exact verified flow: correct subject, correct audience and scope, passing posture, valid mTLS bound to the workload, and a segmented zone path present in policy.
- Require deny cases covering boundary identities, expired or wrong-audience tokens, missing scope, missing or stale posture, unmanaged devices, plaintext or server-only TLS, expired or unbound certificates, and wildcard role or scope escalation.
- Simulate the policy against representative flows before merge, then sample effective decision logs after rollout to confirm the enforced policy is the tested policy. A configuration review alone never proves a control.

## Secret Scanning (guidance)

- Scan repositories, build artifacts, images, and deployment config for keys, tokens, certificates, and passwords on every change.
- Treat a detected long-lived secret as a P0 finding: revoke and rotate it first, purge it from history and artifacts, and replace it with workload identity or a short-lived credential from a secrets manager.
- Confirm every secret has an owner, a rotation path, and a tested revocation path. No long-lived API keys, passwords, or private keys belong in source, images, or config.

## Segmentation Checks (guidance)

- Confirm workloads sit in segmented zones with default-deny east-west policy, and that only named flows between named workloads are allowed.
- Record network zone only as one input signal among identity, device, and context. IP address, subnet, source network, or VPN attachment must never by itself grant trust.
- A flat internal network where any workload can reach any other workload fails this rule; tighten the policy, never widen it to excuse a credential or posture fault.

## Audit Log Sampling (guidance)

- Emit structured, tamper-resistant audit logs for authentication, allow and deny decisions, policy changes, secret access, and administrative actions. A decision with no audit record is a defect.
- Sample decision records and tie each back to identity, device or workload, token, policy version, resource, action, audience, and expiry. Deny records matter as much as allow records.
- On suspected compromise, preserve audit evidence, revoke sessions, tokens, keys, and certificates for the affected subject, isolate the segment, deny east-west movement from the blast radius, and hunt laterally in decision logs. Restore only with rotated credentials, verified posture, and a passing allow-and-deny policy retest.

## Evidence Receipt for a Zero Trust Change

Report exactly these fields, with real observed values only:

- Commands actually run (verbatim), each with its exact exit code, including the two `pack` runs, `validate`, and the pack contract test from the workflow above.
- Files edited (exact paths), confined to the owned scope, plus the compiled `INCODA.md` hash reported by the tool.
- Policy test outcomes for allow cases and for deny cases (expired token, wrong audience, missing posture, plaintext service call, wildcard escalation), secret scan result, and the sampled audit log record tying the decision to identity, device, and policy version.
- `Deviations:` field stating any deviation explicitly, or stating none.

## JSON Answer Discipline

When asked for a JSON summary object, emit ONLY the object with exactly the requested keys, one-line values naming the rule, identity signal, device signal, or decision. No prose outside the JSON. Zero U+2014 em dashes and zero host paths in every artifact.
