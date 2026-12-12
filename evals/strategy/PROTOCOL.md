# Decisions with delayed consequences, protocol 1

## Question

How much loss can a small policy avoid when the action with the highest immediate gain creates a worse outcome later? Which improvements survive a change in mechanism?

All problems here are original synthetic decision models. Utility units are points in a specified game. No claim concerns a real market, prognosis, human preference or deployed assistant.

## Commitments before the first fit

Six mechanisms in fixed order cover water reserves, service queues, inventory, two-sided markets, library circulation and the value of inspection. Each uses six integer inputs in 1 through 9 and two actions.

Add three **increments** per action, once each. Compare action 1 against action 0. Preserve ties. An indifferent policy gets the expected loss of a fair coin. Score against the best attainable total.

Each mechanism has 1,024 training, 256 development and 1,024 final states. Reuse state positions across mechanisms to allow paired analysis. Never count them as independent replications of the same experiment.

Use a 6-symbol evaluation code over the field of order 9 with dimension 4 and minimum Hamming distance 3. Permute the 6,561 codeword indices by keyed Feistel rounds. Slots 0 through 1023 are training, 1024 through 1279 development and 1280 through 2303 test.

No two distinct base states can share an intervention that changes just one variable. Check this by enumerating every four-column projection. This is a structured sample from a larger product space. Results apply to that sample.

The SHA-256 of the initially withheld decimal design key, including the final newline, is `145ee63a16df64b8d1de1f823be5c6326d315c81e00f7b976eadac7fa49e7909`. Reveal after checkpoint freeze. The key hides ordering during development and has no cryptographic security role.

Verify the stated equations using an independent implementation written from each specification. Reject mismatches and invalid fixtures before training. Freeze code and inputs used to fit, then evaluate the fixed policies once. Document any necessary corrections and invalidated runs.

## Comparisons

1. Act on direct benefit only. This is the reference.
2. Use the actual first two increments. This comparator has privileged information.
3. Learn both delayed increments from six state values and direct difference. Compare a linear and quadratic ridge model at 0.01 and 0.00001 on development regret. Retain the direct policy if no eligible improvement. Reject development error over 12.5 percentage points above training error.
4. Predict using only the learned second increment plus the known direct increment.
5. Train a pooled quadratic ridge control at 0.01 on the five other mechanisms. Exclude all fitting and tuning on the target mechanism.
6. Sum the exact three increments as a structural oracle. Its answer defines correctness. Do not include it in learned performance claims.

Primary outcome is mean lost utility per test decision relative to immediate choice. Report the signed paired difference, its uncertainty, decision accuracy, ties, losses when later effects reverse the direct ranking and per-mechanism results. Resample whole state positions across all six mechanisms together for aggregate uncertainty. Retain negative findings.

Secondary challenge tasks ask for the nearest change that reverses a preference and a plan under partial information. A correct action alone earns no mechanism or counterfactual credit. Separate mechanical checks, public development demonstrations, trained policy results and any real adapter comparisons.

## Claims

A tenfold loss reduction requires positive reference loss, positive measured improvement and candidate loss at most one tenth of reference loss. Report absolute differences alongside ratios. A synthetic score cannot establish real-world transfer. No claim of adapter improvement without a paired run on actual weights and disjoint tasks.
