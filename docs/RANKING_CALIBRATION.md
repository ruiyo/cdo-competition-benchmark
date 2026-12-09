# V0.8 评分与双基线标定 / Candidate ranking and calibration

Status: development preview. No official ranking policy is set.

## 1. Scope and existing acceptance

V0.7.1 passed both GitHub-hosted pilot jobs in run 47115735323. Its 34
positive runs include 16 MASOIE/CCSA-DES runs. This establishes the
platform-shaped integration path, not real Codabench deployment or
scientific algorithm quality. The existing SDK, evaluator, datasets,
soft FE budget, and communication score (send count + individual count)
are unchanged. The platform still shows only private per-case diagnostics.

## 2. Baseline reference study

| Profile | Cases | Seeds | Threshold FE/node | Baseline runs |
| --- | --- | --- | ---: | ---: |
| Exploratory calibration | F1/F9/F17/F25 | 2026,2027,2028 | 10,000 | 24 |
| Formal matrix | F1–F28 | 2026,2027,2028 | 3,000,000 | 168 |

Both use budget-mode stopping and the isolated Docker/binary/Unix
runtime. Each baseline is an ordinary SDK submission. CCSA-DES is the
recovered v3 research reconstruction, MASOIE is the previously verified
transport compatibility adapter; neither is claimed to be identical to
the authors' original implementation at every budget.

The exploratory workflow automatically runs the complete 24-run matrix.
It is more informative than the earlier tiny platform tests but must not
be substituted for the formal reference library. The formal workflow
runs one algorithm/case/seed shard. Adding its workflow automatically
starts the new MASOIE F1/2026 shard with a 100,000-FE gate. Only if
1.5 times the linear runtime projection for 3,000,000 FEs/node fits
14,400 seconds does the same job attempt the full-budget run.
A skip is not a formal success. The already completed earlier
CCSA-DES F1 full-budget run is historical evidence, not silently
reused in the new library. Additional shards are explicitly dispatched,
not all 168 launched together.

Formal shards must cover every selected case/seed pair once; the complete
formal plan requires 84 runs for each baseline, and 168 across both.
A successful single shard or any subset is not a complete formal library.
The same evaluator revision, source fingerprint, plan (including budget
and termination) and runtime policy must be used when combining shards.
Each run records the local image ID, tag, any registry digest, and host
metadata. Local image build IDs can differ between independent runners;
this is recorded, not treated as proof of identical dependency versions.
Freeze dependency image digests before formal deployment.

## 3. Trusted result collection

The organizer runs tools/ranking_study.py run, using the generic
rpc_competition runner. It records the source tree SHA-256, evaluator
commit, test plan digest, runtime image identity and exit code.
The collector requires complete matching reports, validates the native
record/counters, and re-evaluates saved final node vectors with the
independent standard evaluator. Numeric metrics are checked against the
recomputed and native values at relative tolerance 1e-10 and absolute
tolerance 1e-8; original verified values are retained for reproducible
aggregation across runners. Counter fields and solution hashes must
match exactly. The new ranking workflow repeats the collection from
raw artifacts on a separate runner. Changed or incomplete reports fail.

These are trusted-organizer engineering artifacts, not arbitrary
participant-supplied JSON. Source and provenance hashes identify
records, but are not digital signatures against a malicious organizer.
Do not accept participant-supplied studies or reference scales. Existing
Codabench receipt signatures remain separate from this offline analysis.

## 4. Candidate scoring (all lower is better)

For case c, let m1 and m2 be the two baselines' median final fitness
over the same fixed seeds. Set fitness center a=(m1+m2)/2 and scale
s=max(|m1|,|m2|,|m1-m2|,1e-12). For candidate final fitness f:

    Q = 0.5 + atan((f-a)/s)/pi

Q is bounded, monotone, and works with signed/zero objective values.
It avoids dividing by an optimum that is unknown or near zero. The
scale floor is a provisional numerical safeguard. It is not a relative
optimality gap, and compresses large deviations.

Let M1,M2 be the two baselines' median node-average communication costs.
For candidate node-average cost C:

    k = max((M1+M2)/2,1)
    H = C/(C+k)
    L = w*Q + (1-w)*H

H is bounded and equals zero at zero communication. All logical
communication counters remain unchanged; no network bytes or time
enter this score. The scale and baseline reference library are fixed
before ranking candidates, not recalculated from the participant cohort.

Given the original mean Euclidean disagreement D and provisional
threshold tau, a run meets consensus when D <= tau. For a violation,
V = 1-tau/D; for a feasible run V=0. Candidate ordering is ascending
lexicographic:

    (number of failed consensus runs, mean L, mean V)

Each case and seed pair receives equal weight (balanced design).
This prioritizes the number of runs attaining consensus over optimizing
quality/communication. For equal failure counts, the combined loss
comes next; violation severity is a tie-breaker, not a feasibility
penalty inside L. Exact ties receive the same competition rank.
A failure of execution is distinct from non-consensus: incomplete,
invalid, or failed executions have no candidate rank at all.
Mean disagreement can hide individual outliers, and the original
soft iteration budget permits different FE overshoots. The formal
consensus rule, overshoot fairness constraints and ranking tie policy
require further study. No change to the existing soft budget is made here.

Sensitivity grid: tau in {1e-3,1e-5,1e-7} in decision-space Euclidean
units; w in {0.8,0.95}; six explicitly provisional policies.
No one configuration is endorsed as the official leaderboard.
Descriptive means, medians, sample standard deviations and paired
win/tie/loss and differences are emitted per problem. Three seeds do
not establish statistically significant superiority; no inference or
independence of different cases is assumed.

## 5. Run and collect

From the prepared repository and built organizer runtime images:

    python3 tools/ranking_study.py run --submission baselines/ccsa_des_sdk --plan test_plans/ranking_calibration.json --output work/ccsa-calibration
    python3 tools/ranking_study.py run --submission work/submissions/masoie_sdk --plan test_plans/ranking_calibration.json --output work/masoie-calibration
    python3 tools/ranking_study.py collect --report work/ccsa-calibration --plan test_plans/ranking_calibration.json --output work/ccsa-study.json
    python3 tools/ranking_study.py collect --report work/masoie-calibration --plan test_plans/ranking_calibration.json --output work/masoie-study.json
    python3 tools/ranking_study.py leaderboard --baseline work/ccsa-study.json --baseline work/masoie-study.json --output work/candidate-ranking

Use new output paths. Optionally pass repeated --candidate for other
organizer-verified studies matching the same plan, revision and runtime.
For formal collection, supply repeated --report arguments for disjoint
shards and test_plans/ranking_formal.json. Incomplete coverage rejects
the entire study; do not create a reference library from a partial matrix.

Outputs: reference.json (per-case reference scales and baseline
descriptive metrics), sensitivity.json (six detailed candidate rankings),
rankings.csv, paired_diagnostics.json and summary.json. Raw baseline
reports include final decisions, actual per-node FEs, communication
counters and profiles. Keep organizer reports private. All candidate
outputs explicitly mark official_ranking_defined=false.

## 6. Acceptance and remaining gates

The ranking core tests cover normalization under scale, signed/zero
values, consensus priority, ties, monotonicity, cohort independence,
mismatched studies and invalid counters. The hosted calibration verifies
24 real runs, independently rechecks artifacts, rejects incomplete and
modified records, and generates six candidate rankings. Synthetic test
fixtures are never used as baseline scores.

Before V1.0: finish the formal matrix, assess sensitivity, add
a defensible explicit soft-budget fairness policy, freeze runtime images,
verify a real Codabench Worker, audit adversarial isolation, and define
hidden instances and the formal scoring rule. A candidate ranking is
not a competition result.

## Hidden-track follow-up

The organizer-only hidden baseline runner also evaluates twelve candidate
quality-aware policies, using frozen per-case gains relative to a common fixed
feasible decision and baseline fitness span. The primary count is joint
quality-and-consensus success, not consensus alone. The original six policies
remain for comparison. None is official. Optional capped plans enforce a
hard per-node FE bound before the oracle call and during receipt validation.
The public uncapped calibration remains a compatibility study. See
[the hidden function suite contract](HIDDEN_FUNCTION_SUITE.md) for the budget
and scoring sensitivity details.
