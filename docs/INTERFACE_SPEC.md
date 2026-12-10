# CDO competition interface specification — draft v0.3

## Scope and compatibility

This specification separates the competition contract from baseline-specific
regression tests. It defines a working **trusted native C++/MPI development
interface**, not a secure submission sandbox or a final public leaderboard.
The original 2025 data and scoring semantics are unchanged. The original
MASOIE-specific engineering regression remains a separate workflow.

## 1. Dataset interface (organizer)

The organizer selects an immutable dataset identity (id, version) and a
dataset provider. Public metadata follows cdo.dataset.v1:
- dataset: id, version
- cases: opaque case id, nodes, dimension, lower_bound, upper_bound.

Participant algorithms must not depend on case IDs, objective identities,
rotation/shift matrices, conflict coefficients, other nodes' objectives,
or complete global topology. At runtime each node gets only the metadata
available through its local API, including its neighbors and local mixing
weights. The public catalog is for development; future hidden case IDs
and cases can be controlled by the organizer.

DatasetProvider exposes identity, case_info, public_catalog, and
score_solutions to the organizer. Legacy2025Dataset implements the original
F1-F28 dataset. The organizer runs tools/prepare.py to verify pinned
source files, apply the F11 typo fix and generate the runtime manifest,
then tools/audit.py to verify integrity and the independent oracle.
A new provider needs its own evaluator/runtime adapter; this version does
not yet implement other providers or new problem generation.

## 2. Native algorithm submission interface

Submission folder:
    submission.json
    agent.cpp
    ...other C++ source files and headers...

submission.json:
    {
      "schema": "cdo.submission.v1",
      "api": "cdo.native.cpp.v1",
      "algorithm_id": "example",
      "sources": ["agent.cpp"]
    }

Each MPI rank executes the same entry point with its own node context:
    #include "framework.h"
    void agent_function(Framework* context) {
        // Your own optimizer; own population, local state, and stopping logic.
        // Call context->submit_final_solution(x.data()) before returning.
    }

The organizer supplies main, the objective oracle, the network and the
measurement harness. The submission does not implement main or the evaluator.
No fixed population size, update operator, communication interval, number of
local iterations, or evolutionary method is imposed.

Supported native calls:
| Purpose | API |
| --- | --- |
| Metadata | get_self_id(), get_agent_num(), get_problem_dim(), get_lower_bound(), get_upper_bound() |
| Neighborhood | get_neighbor_id(), get_adjacent_weights() |
| Objective oracle | local_evaluation(const double*) |
| FE status | get_fes(), get_remaining_fes(), reachMaxEva(), budget_only() |
| Peer messaging | Message_Send, Message_Recv, Message_Isend, Message_Irecv |
| Finish | submit_final_solution(const double*) |

The local objective returns one scalar per d-dimensional point and counts
one FE per valid evaluation. Call reachMaxEva at the optimizer's normal
iteration boundary, not to truncate a complete iteration. Natural early
termination remains allowed unless the organizer test plan selects budget
mode. Each node submits exactly one valid final d-vector (last submission
is retained by the legacy runtime). The algorithm is responsible for
completing all MPI requests before returning.

Messages can use different sizes, tags and communication schedules,
including scalar-only and population messages. An algorithm send costs
1 + the number of individuals in that message; pass the logical individual
count as population_count to the send call. A vector representing one
candidate costs 2; a batch of 300 candidates costs 301. A scalar-only
algorithm message costs 1. Receives are not charged again. Framework control
handshakes are reserved for the organizer's compatibility adapter and are
not a participant algorithm's free communication channel. The current
native wrapper relies on honest accounting, not enforcement against
malicious code.

The development runtime currently supports C++11 and OpenMPI; Eigen is
available. The manifest names only sources, not arbitrary build commands.
Other languages can be supported by adapters to a future transport-neutral
agent contract. Do not claim this version supports Python submissions.

## 3. Test interface (organizer)

An organizer-owned cdo.test-plan.v1 JSON manifest specifies dataset identity,
cases, seeds, max_fes_per_node, termination (natural or budget), and
timeout_seconds. All submissions receive the identical plan for a comparison.
Case-specific and formal resource policies can be versioned later.

    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tools/competition.py catalog --output work/catalog.json
    python3 tools/competition.py build --submission examples/independent_search
    python3 tools/competition.py test --submission examples/independent_search --plan test_plans/interface_acceptance.json --output work/competition/independent

The generic test harness builds arbitrary source manifests through one
compiler path, launches one rank per node, applies seeds and timeouts, and
produces per-run native records and final solutions. A failed compile,
timeout, invalid result, or scoring mismatch fails the test. Use a new
report directory for every invocation. A valid run is not necessarily a
good optimizer.

The interface acceptance plan is deliberately short (38 FEs/node), testing
five original cases and two seeds. It is not a formal performance plan.

## 4. Evaluation interface (organizer)

The common evaluator is tools/standard_evaluation.py. It performs no
algorithm-name, population-size, fixed-iteration, or baseline-specific
checks. The native execution record is schema 2, and the derived
cdo.evaluation.v1 record contains dataset/version, case, seed, status,
solution SHA256, metrics, FE and communication counters and runtime.

For final node solutions x_i in R^d:
- x_bar = (1/N) sum_i x_i.
- fitness = (1/N) sum_i f_i(x_bar), matching the original code.
- disagreement = (1/N) sum_i ||x_i-x_bar||_2.
- mean communication cost = (1/N) sum_i (send events_i + individuals sent_i).
- FE totals, per-node counts, and overrun max/per-node are audit metrics.

The independent scorer checks shape, bounds, finite values, dataset/case/seed,
FE/communication counter consistency and recomputes the objective and
disagreement. A budget-only plan additionally requires every node to
reach its budget. It does not enforce the MASOIE-specific 1500 FE overrun
limit. Soft overrun is recorded; a common fair-use rule for arbitrary
algorithms must be settled before formal rankings.

The organizer can independently re-evaluate a native record and solutions:

    python3 tools/competition.py evaluate --plan test_plans/interface_acceptance.json --case F1 --seed 2026 --record work/competition/independent/F1_2026.native.json --solutions work/competition/independent/F1_2026.csv --output work/rescore.json

The evaluator owns the final metric calculation. The current native record
and accounting still originate from the trusted native runtime linked with
the submitted code; malicious participants can bypass this. The native
contract is not a public contest security boundary.

## 5. Testing and acceptance

The interface workflow tests two different example algorithms:
- independent_search: no messages, seven evaluations per iteration.
- neighbor_search: three evaluations per iteration, single-individual
  messages, with no MASOIE population or optimizer dependencies.

Both use the same dataset, submission, test and evaluation interfaces. A
separate standalone evaluation is compared to the integrated evaluation.
The MASOIE-specific phase 1 checks remain only in tools/run_validation.py.
These examples prove interface flexibility, not competitive performance.

## 6. Before public Codabench deployment

Required: a language-neutral agent API and isolated agent execution, a
trusted local-objective oracle with hidden data outside the participant
filesystem, enforced neighbor-only messaging and organizer-owned message
accounting (no raw MPI/global file access), time/memory/process/network
limits, and robust final solution submission. A transport-neutral API
should support both synchronous and asynchronous algorithms rather than
forcing MASOIE rounds. Validate the generic SDK with multiple genuinely
different algorithms, then attach MASOIE and CCSA-DES as ordinary clients.
Specify consensus tolerance, cross-case normalization, ranking and formal
overshoot fairness separately; this draft does not choose those rules.


## 7. Isolated Agent SDK: consensus-or-budget termination

The Docker Agent SDK supports an organizer-selected
consensus_or_budget plan with consensus_tolerance,
consensus_stable_window, and a finite max_fes_overrun_per_node.
At each completed optimizer iteration, every Agent reports its own current
candidate through check_consensus(x, round_id). The trusted evaluator computes

    disagreement = (1/N) sum_i ||x_i - x_bar||_2

over the reports for that round. The reports are private control-plane data:
an Agent receives only a boolean stop decision, never the center, other
candidates, or global error. This control-plane check is not counted as
neighbor communication cost.

New dual-phase plans explicitly set consensus_error_mode to sum. A complete
round is eligible only if N * disagreement < consensus_tolerance, matching
the strict 2025 node-sum validity gate. Both phases use 1e-3 and a three-round
stable window. The signed disagreement/consensus_error fields remain means;
legacy plans without the mode retain their original mean <= tolerance
semantics. The mode is part of the signed policy. After a stop decision,
additional local evaluations and neighbor communication are rejected.
No numerical minimum-FE floor is imposed by these plans. All Agents
participate in the same round barrier. If any Agent reaches its FE limit and
submits a budget final, incomplete consensus rounds are released as
non-consensus and the remaining Agents continue to their FE limits. An Agent
cannot unilaterally stop early in this mode.

On a consensus stop, each Agent must submit exactly the candidate it
reported in the stopping round. The signed result records the termination
reason, last measured consensus error, stable-check count and stop round.
If consensus is not reached, each Agent must reach the FE threshold; the
existing soft-overrun cap remains enforced by the local oracle. Algorithms
that do not call the optional check API remain compatible and fall back to
the FE limit, but cannot obtain early consensus termination.

Python:
    if agent.check_consensus(candidate, round_id):
        break

C++:
    if (agent.check_consensus(candidate, round_id)) break;
