## Layer 4: Contrastive Zero Trust Exemplars (BAD vs GOOD)

Each pair shows the implicit-trust shortcut to refuse and the verified replacement that satisfies layers 00 to 02. GOOD means: verify explicitly on every request, deny by default on any missing, stale, expired, or ambiguous signal, least privilege for the named task, and a structured audit log record for every allow and deny decision.

### Exemplar 1: Network-Location Trust vs Per-Request Verified Identity

**BAD:**
```python
# Internal subnet is treated as proof of identity.
if request.remote_addr.startswith("10."):
    return grant_admin_session(request)  # no token, no device check
```
*(Fails invariants 1 and 2: IP address, subnet, and VPN attachment grant nothing. A compromised internal host inherits full trust, and no identity, audience, expiry, or posture is ever checked.)*

**GOOD:**
```python
claims = verify_oidc(token, expected_audience="billing-admin", scopes=["billing:read"])
posture = evaluate_device_posture(subject=claims.subject, device_id=device_id)
decision = policy.decide(subject=claims.subject, action="billing:read",
                         device=posture, resource="billing-ledger")
audit_log(decision, subject=claims.subject, device=device_id,
          token_id=claims.jti, policy_version=POLICY_VERSION)
if decision != "allow":
    deny(403, reason=decision)
```
*(Identity first, then device posture, then network and policy, per the verification routing matrix. Internal and external callers meet the identical bar; expired, wrong-audience, or unsigned tokens deny even on the VPN path.)*

### Exemplar 2: Standing Admin Access vs Short-Lived Scoped Credentials

**BAD:** A named operator holds a permanent wildcard admin role (`role: admin`, `scope: *`) in the identity provider, usable at any time, on any resource, with no step-up for privileged actions. One stolen session yields unbounded, unexpiring access.

**GOOD:** The operator requests a short-lived OIDC credential (minutes to low hours) bound to subject, audience, and a single scope such as `billing:refund` for one named task, issued only after phishing-resistant MFA and a passing device posture check (managed, disk-encrypted, patched endpoint). Privileged actions re-evaluate posture per action, not only at first login. Break-glass access, if it exists, is named, time-bound, MFA-gated, and audited, never a shared standing superuser. Policy tests cover both halves: the scoped token allows its named action for the correct subject and device, and denies the same token on the wrong audience, an unmanaged device, or an out-of-scope action.

### Exemplar 3: Shared Static Secrets vs Rotation with Workload Identity

**BAD:**
```yaml
# One long-lived API key shared by every service, pasted into config and images.
SERVICE_API_KEY: "static-key-shared-by-all-workloads"
```
*(Fails invariant 6: no owner, no rotation path, no tested revocation path. Leaking it compromises every caller at once, and revoking it breaks all of them together, so nobody revokes it.)*

**GOOD:**
```yaml
# Workload identity issues a short-lived credential; the secret manager rotates it.
auth:
  workload_identity: "invoice-service"
  token_source: "secrets_manager:short_lived_oidc"
  mTLS:
    cert_identity: "invoice-service"
    rotation: "auto_before_expiry"
```
*(Each workload proves identity with an mTLS certificate bound to its calling identity plus a short-lived, audience-bound OIDC token. Certificates auto-renew before expiry and are monitored per workload. Repository and image scans run on every change; a detected secret is a P0 finding: revoke and rotate first, purge history and artifacts, then replace with workload identity.)*

### Exemplar 4: Flat Network vs Segmented Zones with Default-Deny East-West Policy

**BAD:** All workloads sit on one flat internal network where any service can reach any other over plaintext or server-only TLS. A single compromised workload can move laterally to databases, admin interfaces, and peer services without facing any further check.

**GOOD:** Workloads are placed in segmented zones with default-deny east-west policy expressed as code in version control. Only the named, policy-listed flow is reachable, for example `invoice-service` to `billing-api` on one port with mTLS on both ends:

```yaml
# segmentation policy as code: default deny, one named flow allowed
default: deny
allow:
  - from: invoice-service
    to: billing-api
    port: 8443
    require: ["mTLS(workload=invoice-service)", "OIDC(aud=billing-api, scope=billing:read)"]
deny_east_west: [invoice-service -> billing-db, invoice-service -> admin-console]
```
*(Policy changes land by reviewed diff, pass allow and deny tests before promotion, and deploy staged with rollback. Assume breach: on suspected compromise, isolate the segment and deny east-west movement from the blast radius, then restore only with rotated credentials, verified posture, and a passing policy retest.)*

### Exemplar 5: Unaudited Access vs Immutable Audit Logs

**BAD:** An authorized-or-not privileged call succeeds with nothing but an application log line such as `admin action done`, or no record at all. There is no way to tie the decision to a subject, device, token, or policy version, so repudiation is trivial and lateral hunting after an incident is guesswork.

**GOOD:** Every authentication and authorization decision, allow and deny, emits a structured, tamper-resistant audit record:

```json
{
  "decision": "deny",
  "reason": "expired_token_wrong_audience",
  "subject": "operator:j.ali",
  "device": "managed-laptop-042",
  "token_id": "tok_example_7f2",
  "workload": "billing-api",
  "policy_version": "authz-v12",
  "network_zone": "internal",
  "mfa": "phishing_resistant_passed"
}
```
*(Network zone is recorded as one input signal only, never as the basis of trust. Sampled decisions after rollout must tie back to identity, device, token, and policy version, and policy tests must show the enforced policy is the tested policy. A security decision with no audit record is a defect, not a detail.)*

### Pre-Flight Anchor
1. Does every path, internal included, verify identity, device or workload posture, and policy before access, with deny as the default on any absent signal?
2. Are humans on short-lived, audience-bound OIDC with phishing-resistant MFA, and workloads on mTLS bound to workload identity, with automatic rotation before expiry?
3. Is every role and scope the minimum for the named task, with no standing wildcard admin and no shared static secret anywhere in source, images, or config?
4. Is east-west movement default-deny between segmented zones, with policy as code passing allow and deny tests before promotion?
5. Can every sampled decision, allow or deny, be traced in the audit log to subject, device or workload, token, and policy version?
