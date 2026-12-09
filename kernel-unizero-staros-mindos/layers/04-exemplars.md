## Layer 4: Contrastive Ring-0 Exemplars (WRONG vs RIGHT)

### Exemplar 1: Boot & Upper-Layer Floor Admission (Unizero ABI v1 + StarOS/MindOS)
**WRONG:**
```ts
// BUG 1: top-level const read inside function -> unic SSC1203 refusal!
// BUG 2: unproven index limits[profile] -> SSC4376!
// BUG 3: uz-asi ceiling=0 rejects all images & missing W^X check!
const MAX_CPUS = 256;
export function admit(profile: number, bytes: number, cpus: number): number {
  const limits = [262144, 1048576, 31457280, 67108864, 0];
  if (cpus > MAX_CPUS || bytes > limits[profile]) return -1;
  return 0;
}
```
**RIGHT (Admitted by `unic`, ALL constants local -> ZERO `SSC1203`, exact `UZ_*` codes, `TS == C` identical):**
```ts
function profileCeiling(profileId: number): number {
  if (profileId === 0) return 262144;
  if (profileId === 1) return 1048576;
  if (profileId === 2) return 31457280;
  if (profileId === 3) return 67108864;
  if (profileId === 4) return 0; // uz-asi unbounded
  return -1;
}

export function uzAdmitBoot(abi: number, profileId: number, imageBytes: number, cpus: number, textFlags: number, dataFlags: number): number {
  const UNIZERO_ABI_VERSION: number = 1;
  const UNIZERO_MAX_CPUS: number = 256;
  const CAP_READ: number = 1;
  const CAP_WRITE: number = 2;
  const CAP_EXEC: number = 4;
  const UZ_OK: number = 0;
  const UZ_ERR_WX_VIOLATION: number = -2;
  const UZ_ERR_BOUNDS: number = -3;
  const UZ_ERR_PROFILE_CEILING: number = -4;

  if (abi !== UNIZERO_ABI_VERSION || cpus < 1 || cpus > UNIZERO_MAX_CPUS || imageBytes <= 0) {
    return UZ_ERR_BOUNDS;
  }
  const ceiling = profileCeiling(profileId);
  if (ceiling < 0) return UZ_ERR_BOUNDS;
  if (ceiling > 0 && imageBytes > ceiling) return UZ_ERR_PROFILE_CEILING;
  if (((textFlags & CAP_WRITE) !== 0 && (textFlags & CAP_EXEC) !== 0) || ((dataFlags & CAP_WRITE) !== 0 && (dataFlags & CAP_EXEC) !== 0)) {
    return UZ_ERR_WX_VIOLATION;
  }
  if ((textFlags & CAP_READ) === 0 || (textFlags & CAP_EXEC) === 0) return UZ_ERR_BOUNDS;
  if ((dataFlags & CAP_READ) === 0 || (dataFlags & CAP_WRITE) === 0) return UZ_ERR_BOUNDS;
  return UZ_OK;
}
```

### Exemplar 2: Capability Attenuation + Generation ABA Guard (`U03`)
**WRONG:**
```ts
// Allows privilege escalation if child has bits parent lacks, and ignores generation (ABA use-after-revoke!)
export function derive(parent: number, child: number): boolean {
  return (parent & child) !== 0; // BUG: passes even when child sets extra bits not in parent!
}
```
**RIGHT (Local constants -> zero `SSC1203`, strict subset + generation check + proven array narrowing):**
```ts
export function capAttenuate(parentRights: number, childRights: number): number {
  const UZ_ERR_DENIED: number = -1;
  const UZ_ERR_BOUNDS: number = -3;
  if (parentRights < 0 || childRights < 0) return UZ_ERR_BOUNDS;
  if ((childRights & ~parentRights) !== 0) return UZ_ERR_DENIED;
  return childRights;
}

export function capCheckHandle(
  liveArr: readonly number[],
  genArr: readonly number[],
  rightsArr: readonly number[],
  slot: number,
  expectedGen: number,
  requiredRights: number,
): number {
  const UZ_OK: number = 0;
  const UZ_ERR_DENIED: number = -1;
  const UZ_ERR_BOUNDS: number = -3;
  if (slot < 0 || slot >= liveArr.length || requiredRights < 0) return UZ_ERR_BOUNDS;
  const live = liveArr[slot];
  const gen = genArr[slot];
  const rights = rightsArr[slot];
  if (live === undefined || gen === undefined || rights === undefined) return UZ_ERR_BOUNDS;
  if (live !== 1 || gen !== expectedGen) return UZ_ERR_DENIED;
  if ((rights & requiredRights) !== requiredRights) return UZ_ERR_DENIED;
  return UZ_OK;
}
```

### Exemplar 3: `SHFB` Seqlock + `UNIKV01` Dual-Superblock Recovery (`U05` / `U10`)
**RIGHT (Local constants -> zero `SSC1203`):**
```ts
export function shfbReadStable(seqStart: number, seqEnd: number, frameId: number): number {
  const UZ_ERR_BAD_MAGIC: number = -5;
  if (seqStart < 0 || seqEnd < 0) return UZ_ERR_BAD_MAGIC;
  if ((seqStart & 1) !== 0) return UZ_ERR_BAD_MAGIC; // odd = writer active
  if (seqStart !== seqEnd) return UZ_ERR_BAD_MAGIC;  // torn read
  return frameId;
}

export function unikvPickSuperblock(aValid: number, aGen: number, bValid: number, bGen: number): number {
  const UZ_ERR_BAD_MAGIC: number = -5;
  if (aValid !== 1 && bValid !== 1) return UZ_ERR_BAD_MAGIC;
  if (aValid === 1 && bValid !== 1) return aGen;
  if (bValid === 1 && aValid !== 1) return bGen;
  if (bGen > aGen) return bGen;
  return aGen;
}
```

### Exemplar 4: Formal `OM 0.1` Ring-0 W^X & Refuted Twin (`U15`, Verified by `om check`)
**WRONG:** `when mapped = 0` (single `=` is a syntax error in OM 0.1!).
**RIGHT (`==` / `!=`, `om check --with-twins` -> `CLOSED`, 25 states):**
```om
om 0.1
model uz_wx_invariant
type W = 0..1
type Perm = ordered { NoneP, ReadP, WriteP, ExecP, ReadWriteP, ReadExecP, WriteExecP }
var p[W]: Perm = NoneP
var mapped: 0..3 = 0

action map_write(w in W) when p[w] == NoneP and mapped < 2
  then p[w] := WriteP, mapped := mapped + 1

action map_exec(w in W) when p[w] == NoneP and mapped < 2
  then p[w] := ExecP, mapped := mapped + 1

action make_rw(w in W) when p[w] == WriteP
  then p[w] := ReadWriteP

action make_rx(w in W) when p[w] == ExecP
  then p[w] := ReadExecP

action unmap(w in W) when p[w] != NoneP
  then p[w] := NoneP, mapped := mapped - 1

claim no_wx always (forall w in W: p[w] != WriteExecP)
claim mapped_sync always (mapped == count(w in W: p[w] != NoneP))

twin broken_map_exec {
  action map_exec(w in W) when p[w] == NoneP and mapped < 2
    then p[w] := WriteExecP, mapped := mapped + 1
} expects refute no_wx
```

### Pre-Flight Anchor (Verify Before Emitting Final Code)
1. **ZERO module-level `const` reads inside functions** (`SSC1203` killer: declare all `UZ_*` / `CAP_*` / `PROFILE_*` constants locally inside each function body!).
2. Exact `Unizero` ABI v1 constants and `UZ_*` error codes (`0, -1, -2, -3, -4, -5`)?
3. Strict `W^X` (`!(W && X)`), strict capability subset `(child & ~parent) === 0`, and ABA generation check?
4. `uz-asi` (`profile_id === 4`) treats `ceiling === 0` as unbounded, while `profile_id 0..3` enforce exact byte ceilings?
5. `unic`-clean syntax (`for (let i = 0; ...)`, `if (v !== undefined)` on EVERY array read) and `OM 0.1` exact `==` / `!=` operators, zero U+2014 em dashes?
