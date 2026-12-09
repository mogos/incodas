## Zero Trust Skills: Threat Modelling, Posture, Policy Tests, Scanning, Containment

### STRIDE threat modelling

For each trust boundary, data flow, and privileged action, enumerate Spoofing, Tampering, Repudiation, Information disclosure, Denial of service, and Elevation of privilege. Record the countermeasure for every applicable category (verified identity, mTLS plus signed or encrypted flow, audit log, least privilege, segmentation, posture gate) and name the residual risk owner. A boundary with no countermeasure for an applicable category is an open finding, not accepted risk by silence.

### Identity and device posture checks

Before granting access, verify the human with phishing-resistant MFA and OIDC claims (issuer, signature, audience, expiry, subject, scope), verify the workload with an mTLS certificate bound to its identity and inside its validity window, and evaluate device posture: managed status, disk encryption, endpoint health, patch level, and jailbreak or compromise signals. Deny, step up authentication, or quarantine when any signal fails policy for the requested action, and re-check posture for privileged actions and refreshed sessions rather than trusting first login.

### Verification routing matrix (identity to device to network)

Route every request through identity, then device or workload, then network and policy, in that order. Network position never substitutes for the first two signals.

| Subject | Identity signal | Device / workload signal | Network signal | Decision |
|---|---|---|---|---|
| Human operator | Phishing-resistant MFA, valid OIDC, audience and scope correct | Managed, encrypted, patched device passing posture | Any zone, path allowed by policy | Allow at least-privilege scope for the named task; log decision |
| Human operator | Valid MFA and OIDC | Unmanaged, unencrypted, unpatched, or unknown-posture device | Any zone | Deny sensitive actions; step up or quarantine, policy-scoped read-only only if explicitly allowed |
| Human operator | Missing, expired, wrong-audience, or unsigned token, or MFA failed | Any device | Any zone, including internal or VPN | Deny; network source grants nothing |
| Workload to workload | Valid short-lived OIDC with correct audience and scope | Valid mTLS certificate bound to calling workload identity, in validity window | Segmented zone path present in policy | Allow the named flow only; log decision |
| Workload to workload | Token present but expired, wrong audience, or scope missing | Any certificate state | Any zone | Deny; fix the credential, never widen the network rule to compensate |
| Workload to workload | Any token state | Plaintext, server-only TLS, expired or unbound certificate | Any zone | Deny and raise a finding; require mTLS bound to workload identity |
| Any subject | Identity valid | Posture signal absent, stale, or ambiguous | Internal, external, or VPN path | Deny or step up; absence of a signal is a fail, never an implicit pass |
| Any subject | Revoked, compromised, or contained identity, key, or device | Any state | Subject segment isolated, east-west denied | Deny, revoke sessions and credentials, hunt laterally in audit logs |

### Policy test workflow

Author authorization and segmentation policy as code in version control. Run unit tests before merge for allow cases and for deny cases covering boundary identities, expired tokens, wrong audience, missing or stale posture, plaintext service calls, and wildcard escalation. Simulate the policy against representative flows, require a reviewed diff, deploy staged with rollback, then sample effective decision logs after rollout to confirm the enforced policy is the tested policy.

### Secret scanning and certificate hygiene

Scan repositories, build artifacts, images, and deployment config for keys, tokens, certificates, and passwords on every change. A detected secret is a P0 finding: revoke and rotate it first, purge it from history and artifacts, and replace it with workload identity or a short-lived credential from a secrets manager. Confirm every mTLS certificate is short-lived, auto-renewed before expiry, and monitored per workload identity.

### Incident containment steps

On suspected compromise: preserve audit evidence, revoke sessions, tokens, keys, and certificates for the affected subject, isolate the workload or device segment, deny east-west movement from the blast radius, and hunt laterally in decision logs. Restore only with rotated credentials, patched and verified posture, and a passing allow-and-deny policy retest.
