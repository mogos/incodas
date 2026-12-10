# Layer 3: Exact Commands, Validation Gates and Templates (Zero-Trust Verifier)

## Mechanical gate commands (run in this order, in the fresh clone)
```bash
git -C <tmp> merge --no-edit <candidate>
git -C <tmp> diff --stat <P>..HEAD
git -C <tmp> diff --diff-filter=D <P>..HEAD
# Parent swap: candidate test kept, production sources restored from P, test MUST fail.
git -C <tmp> checkout <P> -- <production sources>
# Negative falsifiers: 1-byte tamper MUST be rejected; broken formal twin MUST refute.
<guard> --self-test
<model-check> good.om ; echo exit:$?
<model-check> broken.om ; echo exit:$?  # refuted twin of the good model, must exit 2
```
Replace `<tmp>`, `<P>`, `<candidate>`, and the guard/model commands with the lane brief values. A Rust lane wraps heavy cargo commands in the shared flock prefix the brief names. Record every command, its exit code, and its decisive output line; a receipt without the exact command is not a receipt.

## Required JSON schema (zero-trust-verdict/1)
Emit one JSON object with exactly these top-level keys:
- `schema`: the literal string `"zero-trust-verdict/1"`.
- `candidate`: the candidate SHA under verification, as given in the brief.
- `parent`: the exact landing parent SHA `P`, as given in the brief.
- `clone`: object with keys `parent`, `candidate`, `merge` (`clean` or `conflict`), naming the fresh disposable clone check.
- `scope`: object with keys `deletions`, `out_of_scope`, `bloat`, `blocked` (boolean), from the diff-stat and deletion gates.
- `build`: object with keys `command`, `exit_code`, `total`, `fail`, `skip`, from the from-scratch clean-clone run.
- `bug_fixes`: list of objects with keys `bug_id`, `test`, `candidate_result`, `parent_result`, `failure_mode`, `credit` (boolean). Empty only when no bug fix is claimed.
- `live_checks`: list of objects with keys `subject`, `probe`, `result`.
- `negative_checks`: list of objects with keys `check`, `expected`, `observed`.
- `benchmark`: object with keys `subject`, `parity`, `host_load`, `workers`, `binary_bytes`, `peak_rss`, `compile_s`, `exec_s`, `min`, `p50`, `p75`, `p90`, `p95`, `p99`, `max`, `geomean`, or an empty object when no speedup is claimed.
- `verdict`: exactly one of `ACCEPT`, `REJECT_AMEND`, `HOLD`, `DISQUALIFIED_HALLUCINATION`.
- `blockers`: list of strings naming each root cause or external blocker; empty only on `ACCEPT`.
- `receipts`: list of strings, each one exact command that was run with its exit code.

## Verdict rules
- `ACCEPT`: fresh-clone merge clean, scope gate clear, `fail == 0`, `skip == 0`, `total > 0`, every claimed bug credited by the parent swap, every live check observed, every negative check rejected or refuted as expected.
- `REJECT_AMEND`: any scope block, test failure or skip, live mismatch, accepted tamper, verifying broken twin, or dishonest benchmark. `blockers` names the root cause and the exact failing command.
- `HOLD`: only an external blocker (system unreachable, credential or service unavailable) prevents verification. Name the blocker and the probe that failed; never invent a live result.
- `DISQUALIFIED_HALLUCINATION`: a claimed bug test passes on the parent. `blockers` lists each non-failing parent-swap test by name.
- Precedence when several apply: `DISQUALIFIED_HALLUCINATION`, then `REJECT_AMEND`, then `HOLD`, then `ACCEPT`.

## Receipt discipline
Every receipt string is a runnable command plus its observed exit code, for example `git diff --stat P..HEAD (exit 0)`. Paraphrases, pasted prose summaries, and commands never run are refused. Zero em dashes in the whole object, including blocker text and refusal reasons.
