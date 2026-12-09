# DCBO hidden function suite contract

Status: engineering design and provider-contract test. This document contains no
hidden objective formulas, function identifiers, seeds, optima, matrices or
instance parameters.

## 1. Dataset tracks

- Public development track: the pinned F1-F28 dataset remains unchanged. It is
  for algorithm development, reproducibility and interface debugging.
- Private instance-OOD track: new instances from public function families, with
  independently generated shifts, rotations, local parameters and topologies.
- Private family-OOD track: function structures and compositions absent from
  the public F1-F28 family set. This is the primary generalization test for a
  formal competition.

New hidden tests must not be created by merely renaming F1-F28 or changing
their seeds. The hidden provider owns the objective implementation and the
private test plan.

## 2. First hidden-suite proposal

The first release should contain four broad families, three independently
generated instances per family, and two evaluation seeds per instance. This
gives 12 hidden cases and 24 paired runs per submission.

The four family categories are: nonseparable multimodal landscapes; hybrid
and composition landscapes; ill-conditioned, deceptive or plateau landscapes;
and heterogeneous node-local objectives with conflicting local optima.

Use a balanced mix of 20, 40 and 81 nodes. Start with 100 dimensions and include
a separate higher-dimensional slice only after the resource preflight. Hidden
instance generation must independently control rotations, shifts, local
parameters, graph topology and heterogeneity. A dynamic-drift suite should be
a separate track, not mixed into the first static hidden-function release.

These categories are public at a high level; exact formula identities,
compositions, generator code, case IDs, seeds, parameters and reference values
remain private.

## 3. Provider boundary

The public code defines only the DatasetProvider interface. The actual private
provider module, private plan and function data are installed on the
administrator-controlled Bridge host, outside this repository.

The hidden provider must implement:

- identity: a private dataset ID and version;
- case_info(case): organizer-only dimensions, bounds and node count;
- public_catalog(): only the dataset identity and the generic hidden-private
  track marker; no cases, function names, seeds, parameters, matrices or optima;
- create_local_oracle(case): the evaluator-side local oracle for each Agent;
- score_solutions(case, final_vectors): an independent scorer that recomputes
  final metrics rather than trusting participant-reported values.

The evaluator validates node metadata, dimensions, bounds, reciprocal connected
topology and row-stochastic neighbor weights before launching agents. These
checks do not consume the participant's FE budget.

## 4. Secret placement and output policy

Keep the provider module, hidden plan, generator seeds, function parameters,
rotation/shift matrices, optimum/reference values and detailed per-case reports
outside the public repository, public GitHub Actions artifacts, Starting Kit,
participant container, scoring container and downloadable logs.

The Bridge is the only component allowed to load the private provider and plan.
Agent containers receive only their own local oracle interface and their own
neighbor communication endpoint. The scoring program receives only the signed
minimal receipt and public verification key.

For the hidden track, leaderboard columns use opaque case ordinals rather than
function names. Participant-visible reports must not contain hidden case IDs,
seeds, formulas, generator parameters or per-case audit details. Detailed
organizer reports remain on the private evaluation host.

A hidden dataset version is frozen for a competition round. Do not rotate
instances between submissions in the same round, because that would make
scores incomparable. Rotate or refresh the private test version between
competition rounds, with a new signed policy version.

## 5. Required tests before enabling the hidden track

1. Provider isolation: the provider and data directories are outside the public
   repository, permission-restricted, and unavailable inside Agent containers.
2. Provider contract: every case has valid dimensions/bounds, connected
   reciprocal topology, stochastic neighbor weights, finite local values and
   an independent scorer.
3. Determinism: the same hidden dataset version and seed reproduce the same
   local objective values and reference scores.
4. Locality: Agent i cannot query Agent j's local objective, state, files or
   oracle; only direct neighbors are reachable.
5. Family OOD: hidden family identifiers and implementation do not overlap the
   public F1-F28 family set or public objective source.
6. Privacy: recursively inspect outer competition ZIP, Starting Kit, nested
   archives, CI artifacts, logs and output files for hidden provider code,
   private plans, case IDs, seeds, matrices, optima and secret sentinels.
7. Execution: run Python and C++ examples and trusted baselines through the
   injected provider at a small smoke budget, then verify FE, communication
   accounting, final-vector scoring and signed receipts.
8. Leakage: participant-visible scores and audit outputs must not expose raw
   hidden case IDs, seeds, objective names or per-case reference values.
9. Generalization: report public-to-hidden performance gaps and per-family
   success/consensus rates privately; do not use raw fitness averages across
   differently scaled functions as a leaderboard score.

## 6. Current scope

The public repository contains the private-provider loader, hidden
Bridge mode, hidden policy support, hidden bundle builder, and
`tools/validate_private_dataset.py`. CI tests these interfaces with a synthetic
provider only. A separate organizer-only package has now been generated for
the first private round: 4 objective families, 3 instances per family, 12
opaque cases, 100 dimensions, 20/40/81 nodes, 2 seeds per case and 24 paired
runs. Its objective implementation, master seed, plan and case map are not
committed to this public repository. The initial 2,000-FE/node budget is a
smoke/pilot setting, not the final official budget. Trusted baseline comparison is available through
`codabench/run_private_baselines.py`; it runs organizer-selected submissions
through the same Bridge and writes a private per-case/per-family report.


## 7. Organizer-side validation

Install the private package on the trusted Bridge host, then run
`python3 tools/validate_private_dataset.py --provider-dir ... --data-dir ...`
with `--require-first-suite` for the initial 12-case round. The validator
checks private path permissions, provider/catalog opacity, node metadata,
reciprocal connected graphs, local objective determinism, finite values and
independent scoring. Its report is owner-only and omits case IDs and seeds.


## 8. Trusted baseline comparison

After installing the private package and preparing the baseline SDK submissions,
run `codabench/run_private_baselines.py` with the private provider/data paths,
persistent Ed25519 key pair, and at least two `--algorithm NAME=PATH` inputs.
The report is written outside the public repository with owner-only permissions.
It compares fitness only within the same hidden case and seed and summarizes
families separately; it does not create an official cross-family raw-fitness
ranking.


## 9. Bridge request lifecycle

The Bridge request protocol binds a request to the active policy and submission
content, rejects stale/replayed nonces, caches completed receipts by a stable
job digest, and accepts an administrator cancellation request. Hidden mode
also checks Linux Unix-socket peer credentials against the operator-approved
ingestion UID/GID. The current concurrency default is one active optimizer
job; the threaded server exists so cancellation and duplicate retries can be
handled while a job is running. Platform cancellation callbacks and the
production Worker UID/GID still require live operator integration.


## 10. Stage-two baseline study and candidate calibration

The organizer CLI accepts `--calibrate` for the two designated baseline IDs
(`masoie_sdk` and `ccsa_des_sdk`). It passes the **inner** submission archive to
the Bridge, verifies its signed receipt and source digest, then validates every
case/seed and the evaluator-owned FE and communication counters. Each complete
baseline receipt is checkpointed in an owner-only directory outside the public
repository and outside the provider/data directories. Reusing the checkpoint
requires identical policy, private input snapshot, committed evaluator, runtime
image identities, submission archive and verification key. A partial baseline
matrix is not a valid checkpoint. Retain the same directory for retries; use a
new report path. A clean committed checkout is required.

Run on the approved trusted Linux/Docker host, with prepared MASOIE source:

    python3 codabench/run_private_baselines.py \\
      --provider-dir /opt/cdo-private/provider \\
      --data-dir /var/lib/cdo-private \\
      --private-key /opt/cdo-keys/private.pem \\
      --public-key /opt/cdo-keys/public.pem \\
      --algorithm CCSA-DES=baselines/ccsa_des_sdk \\
      --algorithm MASOIE=work/submissions/masoie_sdk \\
      --checkpoint-dir /var/lib/cdo-studies/receipts \\
      --output /var/lib/cdo-studies/baselines-v1.json --calibrate

The candidate-only reference library uses case-specific baseline medians and
six provisional consensus/fitness weight settings from ranking_core. Raw
fitness values are never averaged across different cases. The report records
actual FE ranges and flags a provisional >1% budget overshoot for fairness
review. The 2,000-FE smoke threshold is not a fair formal budget by itself:
CCSA-DES advances by 172 FEs per round, while MASOIE uses population batches.
Do not treat candidate ranks as official results until the budget policy is
approved and the real hidden baseline matrix is completed.

Public CI uses only synthetic provider fixtures. It tests a four-run hidden
multi-case round through packaged ingestion, credential-checked Unix Bridge,
Docker agents, receipt verification and packaged scoring, plus both actual
baseline SDK packages on the synthetic provider. The organizer cancel client
unwraps the outer archive before deriving the job identity, matching ingestion.
The actual hidden test pack, checkpoints and detailed results must never be
uploaded to public GitHub Actions artifacts. Production Worker approval and
platform cancellation integration remain required.

### Fixed-consensus quality diagnostic

The baseline study also evaluates the same constant feasible decision (zero
clipped to the domain) at every node using the organizer's independent scorer.
It records per-case references privately, paired improvements and the median
of a symmetric scaled fitness difference, and flags runs within a provisional
1e-5 scale of that reference. This is a diagnostic for apparent consensus
without meaningful optimization, not an optimum or a submitted run, and does
not change the candidate ordering or cause automatic disqualification.
The reference values are never added to participant-facing scoring outputs.

## 11. Capped FE policy and quality-aware calibration

An organizer may add the optional integer `max_fes_overrun_per_node` to a
budget-mode plan. In that mode, the evaluator rejects an entire FE request
before calling the local oracle if it would exceed B + cap. The independent
result verifier, single/multi signed receipt validators and ranking-study
validator also check the bound. Zero means exact budget. The native harness
rejects capped plans because it cannot enforce the cap before an oracle call.
Uncapped legacy plans retain the old soft-budget semantics; they are not
suitable for formal competition fairness without an explicit approved cap.
The allowed interval and cap must be communicated in competition rules.
Existing agents must choose batch sizes/iteration schedules that fit the cap;
there is no silent truncation of the requested batch or partial return.

For the existing SDK ports, CCSA-DES uses 172 FEs per iteration; its worst
complete-round overshoot is 171. MASOIE uses an initial population of 300
and at most 1,500 FEs per complete round; for budgets above 300 its worst
overshoot is at most 1,499. A threshold of 150,000 and cap of 1,500 are
therefore a provisional <=1% compatibility option, not a finalized budget
or proof of runtime suitability. The original 2,000-FE plan is exploratory.
Use an alternative owner-only plan within the private data directory and
pass `--plan /var/lib/cdo-private/alternative-plan.json` to the study runner.
Use a separate checkpoint directory and fresh report path for each study.
A hidden pilot bundle is rejected if its worst-case wait allowance exceeds
its 7,200-second phase limit. Long calibration jobs must be scoped separately.

The old six candidate policies remain for comparison. A separate quality-aware
reference freezes each case's constant-consensus fitness and the span of the
fixed reference plus all designated-baseline observations, with a 1e-12
numerical floor. Normalized gain is (fixed fitness - achieved fitness)/span.
The additional twelve candidate policies combine the original three consensus
tolerances, two fitness weights, and two minimum normalized gains (0.001 and
0.01). They rank by the number of runs jointly satisfying quality and consensus,
then bounded fitness/communication loss. Objective shifts and positive scale
changes do not alter normalized gain when the span is non-degenerate and the
numerical floor is inactive. This is a sensitivity study, not an approved rule:
zero may be an unusually good point, and thresholds must be calibrated on the
real hidden suite before use. Private references and scores stay organizer-only.
