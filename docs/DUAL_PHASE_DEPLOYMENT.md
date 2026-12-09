# Dual-phase competition engineering pilot

The organizer generates one private import ZIP with two distinct tasks and phases.
The public validation plan defaults to all F1–F28, two seeds and an exact 40
FE/node smoke budget. This is not a scientifically calibrated competition
budget. A smaller or adjusted public capped plan can be supplied; total
requested runtime must fit 7200 seconds. The hidden plan comes only from the
private provider and stays outside the repository. No official ranking yet.

On the approved host, stage the two datasets, two distinct persistent
Ed25519 key pairs and two owner-controlled endpoint directories. The private
companion repository's prepare_dual_worker.py validates this setup, freezes
the public plan, verifies both bundle policies, and writes two launch scripts.
Do not reuse CI keys or development seeds.

The underlying public generator accepts:

```bash
python3 codabench/build_bundle.py --profile dual \
  --output /organizer-only/dual-v1 \
  --validation-public-key /organizer-only/validation.pub \
  --public-key /organizer-only/test.pub \
  --plan /organizer-only/data/test_plan.json \
  --nodes-json /organizer-only/data/nodes.json \
  --image APPROVED_ADAPTER_DIGEST --queue APPROVED_QUEUE_VHOST \
  --start 'YYYY-MM-DD HH:MM:SS' --validation-end 'YYYY-MM-DD HH:MM:SS' \
  --test-start 'YYYY-MM-DD HH:MM:SS' --test-end 'YYYY-MM-DD HH:MM:SS'
```

All timestamps are UTC, operator-selected and sequential. Use
--validation-plan to supply a public capped plan instead of the default.

Only the organizer imports CDO_Codabench_Dual_Phase_Pilot.zip.
Do not share the entire ZIP; its test adapter contains the private policy.
The Starting Kit alone is distributable. The code submission is still
a ZIP containing only submission.zip, with the SDK manifest and Agent source.

Task routing is fixed in trusted ingestion metadata, not participant input:

| Phase | Ingestion-only endpoint | Dataset | Score keys |
| --- | --- | --- | --- |
| Validation | /run/cdo-validation/evaluate.sock | public F1–F28 | validation_* |
| Test | /run/cdo-test/evaluate.sock | hidden provider | test_* |

Each Bridge accepts requests for only its own signed policy, runs separate
non-root agents, and uses its own persistent signing key and job store.
Neither scoring nor agents receive either Bridge mount. Require approved
task-specific mounts for ingestion where supported. If the operator cannot
guarantee task-scoped routing or approved trusted ingestion, do not deploy.
Never expose the Docker socket to participant code.

Auto-run is enabled for the dual pilot; registration remains manual.
Validation metrics are visible through the public diagnostic leaderboard;
test metrics, logs, predictions and scoring output are hidden. The final
phase allows one submission and does not auto-migrate other submissions.
The organizer must review the imported configuration, test the actual
phase/leaderboard behavior and access controls, calibrate budgets and choose
the final ranking before any public launch. A successful GitHub test is not
a live Codabench deployment.

## Formal-budget candidate and scheduled evaluation

The optional public plan test_plans/codabench_validation_formal_candidate.json
covers 28 functions, three seeds, 3,000,000 FEs/node, and a proposed
3,000-FE allowance. Its per-run timeout is a provisional operator input, not
a measured guarantee. Formal hidden plans remain private. Keep the pilot
defaults for engineering checks.

An operator can explicitly pass --validation-execution-seconds and
--test-execution-seconds (7200 seconds by default; up to 14 days in the
generator). Extended limits require a dedicated approved queue. The builder
checks the conservative *serial* sum of per-pair deadlines plus startup,
compilation, cleanup and adapter margin; it does not assume a parallel speedup.
The actual Codabench installation, broker, container timeout and queue must
support the chosen values. Generation alone is not production authorization.

A Bridge can be started with --pair-workers 1..4 and --agent-slots N, in
addition to --max-concurrent-jobs 1. The scheduler reserves max(8,nodes)
Agent-equivalent slots per pair, accounting conservatively for the 1-GiB
compiler versus 128-MiB Agent caps. Both Bridges need separate, explicitly
allocated shares of host resources, plus CPU, broker and operating-system
headroom. Slots bound scheduled container counts, not measured memory/CPU
or host-wide capacity. Keep external Codabench dispatch at one distinct
submission per Bridge; the Bridge rejects another distinct job while busy.

Each successfully signed case/seed checkpoint binds to the immutable
provider/data snapshot, evaluator commit, image IDs, policy, verification key
and exact submitted bytes. A complete ordered receipt is issued only after
all pairs validate; cancelled/failed jobs never yield a partial score.
Use durable owner-only job directories and unchanged inputs/keys for retries.
The scheduler labels containers, checks cleanup before storing a pair and
refuses restart with surviving labeled containers. The operator must reconcile
orphan containers on the trusted host; no automatic broad cleanup is used.
Keep plan/data and keys immutable during execution. Do not share checkpoint
directories or raw receipts with participants. The implementation is
single-host resource-limited scheduling, not a cluster scheduler.

## Consensus-or-budget stop policy

Both phases must use the same termination mode. For early consensus, the
organizer plan selects consensus_or_budget, a finite FE overrun cap,
consensus_tolerance and consensus_stable_window. The initial candidate is
1e-3 for three consecutive completed optimizer rounds; calibrate it against
the formal baselines before freezing the competition. The SDK Agent calls
check_consensus(candidate, round_id) at an iteration boundary. The trusted
Bridge computes the documented mean Euclidean disagreement over all Agent
candidates and returns only a boolean stop signal. It does not expose the
global center, other candidates or the error to participant code. This
control-plane check is excluded from neighbor communication cost.

All Agents meet at the same consensus-check round. A budget-final Agent
releases incomplete rounds; remaining Agents continue until their own FE
limits. If consensus is reached, each Agent must finish with exactly the
candidate it reported in the stopping round. If no Agent invokes the check
API, the run remains compatible and ends at the FE limit. The signed receipt
records termination_reason, consensus_error, consensus_stable_checks and
consensus_stop_round; scoring validates these fields independently.
