# CDO competition — Participant Technical Guide

**Development release 0.8-preview · Agent protocol cdo.agent.jsonl.v1 · Status: prototype**

This guide is the participant-facing technical contract. It explains how to
implement, package and locally test an algorithm without editing the organizer's
benchmark, evaluator or launch logic. It will be versioned with the SDK; the
formal competition announcement will specify the final dataset, budgets,
resource limits, ranking rules and supported runtime versions.

## 1. Problem and information constraints

For each instance, N agents minimize the mean of their local objective
functions while seeking agreement on a D-dimensional decision vector:

    minimize F(x) = (1/N) sum_i f_i(x)
    subject to x_i = x_j at consensus, x_i in [lower, upper]^D.

An agent may evaluate only its own local black-box objective and exchange
messages only with its immediate neighbors. The complete objective functions,
their analytic expressions, transformation matrices, other agents' objective
values, hidden instance parameters and global evaluation are not exposed by the
agent API. The original public F1–F28 dataset remains available for development;
public data is not a secret test set. Do not design algorithms that exploit
known instance identities, stored optima or analytic expressions of these
public objectives.

Algorithms may maintain one or many candidates, learn parameters, use surrogate
models, choose communication intervals, or implement other black-box search
and consensus strategies. The framework does not prescribe a population size
or an iteration structure.

## 2. Architecture

The organizer owns the dataset provider, objective oracle, message broker,
test plan, FE accounting, final solution collection and scorer. Each node
executes a separate copy of the submitted program, with its own random seed
and local state. The evaluator assigns identity from the connection, not from
a request field supplied by the participant.

The Python and C++17 SDKs communicate with the same service over standard input/output using one UTF-8 JSON object per line. The runtime is selected by the submission manifest. Native C++/MPI remains a separate trusted research/development interface (see INTERFACE_SPEC.md), not an isolated submission track. The isolated C++ SDK does not expose MPI. Additional languages require separate runtime adapters.

In Docker mode the evaluator starts a separate restricted container per node,
with no network, a read-only submission mount, no benchmark data mount, a
non-root user, and resource limits. Docker is the default local test backend.
The explicit process backend is for trusted local debugging only and is NOT
an isolation boundary. Neither development backend is yet a certified
adversarial public competition service.

## 3. Submission package

Your submission directory contains:

    submission.json
    agent.py
    ... optional local Python modules and small model/data files ...

Example submission.json:

    {
      "schema": "cdo.submission.v1",
      "api": "cdo.agent.jsonl.v1",
      "algorithm_id": "my_optimizer",
      "language": "python",
      "entrypoint": "agent.py"
    }

For Python, entrypoint must be a root-level .py file. For C++, use the same schema and api, set language to "cpp", replace entrypoint with sources (a list of relative .cpp/.cc/.cxx paths), and implement exactly one main() in the source set. See [C++ SDK Guide](CPP_SDK.md). The algorithm ID uses letters,
digits, underscores or hyphens (1–64 characters; starts with an alphanumeric
character). Package regular files only, with no symbolic links, special files
or external paths. The current staging limits are 32 MiB and 2048 files.
The organizer selects the runtime; do not submit a Dockerfile, custom launch
command, evaluator or package-install command. The Python runtime provides Python 3.12, the standard library and NumPy 2.2.6. The C++ runtime provides C++17, Eigen and nlohmann/json from the organizer image. No participant dependency installation is allowed. C++ source is compiled once per test invocation inside a restricted build container in Docker mode, with a fixed compiler command, a read-only source mount and a separate output mount. The resulting executable is mounted read-only in each agent container. A formal packaging/archive format will
be announced for platform submissions.

## 4. Quick-start example

    import random
    from cdo_agent import Agent, log

    agent = Agent()
    rng = random.Random(agent.seed)

    def sample():
        return [rng.uniform(agent.lower_bound, agent.upper_bound)
                for _ in range(agent.dimension)]

    best = None
    best_f = float("inf")
    while not agent.budget_reached:
        population = [sample() for _ in range(7)]
        for x, fitness in zip(population, agent.evaluate_batch(population)):
            if fitness < best_f:
                best, best_f = x, fitness

    log("Completed local evaluations:", agent.fes)
    agent.finish(best)

This minimal algorithm intentionally uses no communication; it is an API
example, not a competitive solution. For a peer-learning example see
examples/rpc_neighbor_search/agent.py.

Create one Agent object at program start. All algorithm logs must use stderr
(e.g., log(...)); stdout is exclusively reserved for protocol frames. After
finish, return from the program normally. Every node must submit one final
in-bounds D-vector and exit with code 0.

## 5. SDK reference

| Member or method | Semantics |
| --- | --- |
| node_id | Local node ID, zero-based |
| node_count | Number of participating nodes |
| dimension | D |
| lower_bound, upper_bound | Inclusive scalar search bounds |
| neighbors | Tuple of immediate neighbor IDs, excluding self |
| weights | Dict of neighbor ID to original mixing weight |
| seed | Organizer-derived uint64 node seed |
| max_fes, termination | Local budget and natural/budget-only policy |
| fes, sent_events, sent_individuals | Latest server-reported counters |
| budget_reached | True when fes >= max_fes |
| evaluate(x) | Evaluate one D-vector at this node |
| evaluate_batch(points) | Evaluate a nonempty batch; returns scores in order |
| status() | Refresh authoritative counters |
| send_vectors(peer, vectors, tag=0) | Send a batch of D-vectors to one neighbor; returns delivered boolean |
| send_scalar(peer, value, tag=0) | Send one finite scalar to one neighbor; returns delivered boolean |
| receive(peer=None, tag=None, block=True) | Receive matching message or closed/empty indication |
| poll(peer=None, tag=None) | Nonblocking receive |
| finish(x) | Submit final D-vector and close the agent's optimization session |
| log(...) | Write debugging output to stderr |

Use Python numeric sequences or NumPy arrays; the Python SDK converts numeric elements to JSON-compatible float values. Use cdo::Vector and cdo::Population in C++; the [C++ SDK Guide](CPP_SDK.md) describes the equivalent member and method names. All numbers must be finite; objective
points and final solutions must be within inclusive bounds. Communication
vectors must have length D but need not lie within the search bounds, allowing
velocity/direction states. The broker charges all D-vectors as individuals.
Scalar messages are for scalar state, control signals or metadata; do not
encode candidate vectors as scalars, tags, timing signals, files or logs to
evade accounting. The organizer cannot infer the semantic meaning of an
encoded scalar, so such use must also be prohibited by competition rules.

A send is nonblocking with respect to the receiver's algorithm: it queues a
message and acknowledges admission. There is no global barrier in the
protocol. Blocking receive waits for a matching message or closure; poll
returns immediately. A null peer matches any local neighbor; a null tag
matches any tag. Tags are nonnegative int32 values. Messages are delivered
at most once, FIFO in broker arrival order among matching messages.
Asynchronous arrival order may vary between executions despite fixed seeds.

A successful receive returns:

    {
      "message": {
        "sender": 1,
        "tag": 42,
        "kind": "vectors",
        "vectors": [[... D coordinates ...]]
      },
      "closed": false
    }

Scalar messages instead contain kind="scalar" and value. If no matching
message exists, message is null. closed=true means all selected senders have
finished; already queued matching messages can still be drained. If a
neighbor has already finished, a new send to that neighbor returns false and
is not charged, because the message was not admitted. Algorithms may finish
at different times. Do not wait for a message that your communication
schedule does not guarantee; deadlocked or excessively slow runs time out.

Example neighbor exchange, using one candidate and one scalar message:

    for j in agent.neighbors:
        agent.send_vectors(j, [best], tag=0)
        agent.send_scalar(j, best_f, tag=1)
    for j in agent.neighbors:
        population = agent.receive(peer=j, tag=0)
        value = agent.receive(peer=j, tag=1)
        if population["message"] is not None:
            candidates = population["message"]["vectors"]
            # Use the candidates in your own optimizer.

## 6. Budget, communication and evaluation

Each accepted local objective evaluation costs one FE per point, including
every point in a batch. The evaluator, not the submission, maintains the
counter. The original soft budget is retained: finish your normal iteration
and check budget_reached at its boundary. The last iteration may exceed the
budget. Record actual FE counts; do not artificially enlarge the last
iteration. In natural mode an algorithm may stop early according to its own
convergence condition. In budget mode every node must reach its assigned
budget. At least one valid evaluation per node is required. The original
default is 3,000,000 FEs/node; the development plans use small budgets only
for interface testing. A common formal overshoot fairness policy is still
to be finalized.

A delivered send to one neighbor costs 1 + P where P is the number of
D-vectors in that message. A scalar message costs 1; receiving does not add
another charge. Sending the same 300-vector population to two neighbors
costs 602. The broker derives P from the validated payload, not an algorithm
declaration. Each vector-shaped communication payload counts even if it
represents auxiliary state. Private local computation does not itself
incur communication cost.

Let x_i denote each node's submitted vector and x_bar their mean. The
organizer computes:
- fitness: mean_i f_i(x_bar), lower is better;
- disagreement: mean_i Euclidean norm(x_i - x_bar), lower is better;
- mean communication cost: mean_i (send_events_i + transmitted_vectors_i);
- audit metrics: actual per-node FEs, FE overrun, total communication and
  runtime.

No participant-reported fitness, consensus result, FE total or communication
total is accepted. The final competition has not yet selected a consensus
tolerance, cross-instance normalization, ranking aggregation or tie-breaks.

## 7. Development and local testing

Linux or WSL2 with Python 3, Git, Docker and NumPy is recommended. Clone the
organizer's released development repository when it is made available. From
its root:

    sudo apt-get update
    sudo apt-get install -y git python3 python3-numpy
    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tools/competition.py catalog --output work/catalog.json

For trusted debugging without Docker, install g++, nlohmann-json3-dev and libeigen3-dev if testing C++, and use a local Python NumPy installation if needed (its version may differ from the Docker runtime):

    python3 tools/rpc_competition.py \
        --submission examples/rpc_neighbor_search \
        --plan test_plans/rpc_interface_acceptance.json \
        --output work/my-debug-run \
        --backend process

For the isolated development backend, install Docker separately and ensure
your user can run the Docker CLI. Build the organizer-controlled runtime:

    docker build -f docker/agent-python.Dockerfile \
        -t cdo-agent-python:0.6.2 .

    python3 tools/rpc_competition.py \
        --submission examples/rpc_neighbor_search \
        --plan test_plans/rpc_docker_acceptance.json \
        --output work/my-isolated-run

For an isolated C++ submission, build the C++ image and use the same evaluator:

    docker build -f docker/agent-cpp.Dockerfile -t cdo-agent-cpp:0.6.2 .
    python3 tools/rpc_competition.py \
        --submission examples/rpc_cpp_search \
        --plan test_plans/rpc_docker_acceptance.json \
        --output work/my-cpp-run

Replace --submission with your own directory. Reports must be in a new empty
directory outside the submission. The test plan is organizer-owned; changing
it is permitted only for your own development experiments, not leaderboard
submissions. The Docker acceptance plan runs F1 with one seed; the process
interface plan covers F1/F9/F17/F25/F11 with two seeds. Neither is a formal
performance comparison.

Each report includes summary.json, runs.csv, per-case/seed evaluation JSON,
trusted native-style metric JSON, final solution CSV, and bounded per-node
stderr logs. An invalid request, compile/runtime failure, missing solution,
timeout or failed scoring check invalidates the run.

## 8. Wire protocol reference

This subsection enables future language adapters. All requests are sequential
JSON Lines with monotonically increasing integer id, starting at 1. Only one
request is in flight per agent. Responses echo id and have ok=true/result or
ok=false/error. The latter invalidates the run. Do not add arbitrary fields.

Example handshake:
    {"id":1,"op":"hello"}

Example evaluation request:
    {"id":2,"op":"evaluate","points":[[... D coordinates ...]]}

Example responses:
    {"id":2,"ok":true,"result":{"values":[12.3],"fes":1,"max_fes":38,"budget_reached":false,"sent_events":0,"sent_individuals":0}}

Request operations and exact additional fields:
| op | Fields |
| --- | --- |
| hello | None |
| status | None |
| evaluate | points |
| send_vectors | peer, tag, vectors |
| send_scalar | peer, tag, value |
| receive | peer, tag, block |
| finish | x |

hello returns api, node_id, node_count, dimension, lower_bound, upper_bound,
neighbors (list of {id,weight}), seed, max_fes, termination. The server
binds the request to its pipe's node identity. There is no op for evaluating
other nodes, querying a global objective, declaring a communication count,
or obtaining the private dataset. All requests and responses must fit within
2 MiB; evaluate/send vectors support up to 2048 vectors provided the frame
also fits. Mailboxes currently allow up to 256 messages and 4 MiB serialized
payload per receiver, with a 32 MiB total serialized payload bound; exceeding
a limit fails the run. These are engineering resource limits, subject to
revision for the formal competition. Docker limits in the prototype are
128 MiB memory per node, one CPU quota, 32 PIDs, 64 file descriptors, and
16 MiB private scratch. No network access or writable submission files.
The local test-plan timeout applies to each run including startup. C++ compilation is a separate step with a 180-second time limit, 1 GiB memory, 64 PIDs, a 256 MiB scratch filesystem and a 32 MiB executable limit in Docker mode. The compiler container is not given the dataset or evaluator files. Runtime agents still use the common 128 MiB and one CPU quota. These limits are provisional; formal budget and resource feasibility must be measured.

## 9. Release and compatibility

- 0.2: repaired original benchmark, native MPI engineering acceptance.
- 0.3: algorithm-independent dataset, test and evaluation interfaces.
- 0.4: JSONL agent protocol, Python SDK, separate broker/oracle and Docker
  isolation prototype. Native MPI is a separate trusted development track.

- 0.5: C++17 SDK, NumPy 2.2.6, isolated C++ compilation, and MASOIE SDK compatibility adapter. Consult the multilingual workflow for actual acceptance status.

- 0.6-preview: recovered CCSA-DES research implementation, vectorized organizer oracle and resource profiling. The V0.6 preview retained the public protocol, submission format and the V0.5 runtime images. Consult the actual validation reports.

Current limitations: Python and C++17 are the only isolated runtimes; formal-budget throughput, adversarial security hardening, additional languages/dependencies, author-original CCSA-DES verification (the recovered research reconstruction is distinct), baseline scientific equivalence, archive ingestion, Codabench and public leaderboard rules are not yet accepted. The Docker controls reduce direct
access but do not prove that containers are a sufficient public security
boundary. Resource exhaustion, side channels, host isolation and fair
overshoot rules still require review. Consult the version and validation
reports in the repository before using a development release.

## 10. Engineering profiling and baseline examples

Per-run profile JSON records wall time, total FEs, throughput, serialized request/response traffic, oracle/JSON processing times and sampled resource indicators. These are engineering diagnostics, not ranking metrics. See [resource study](RESOURCE_STUDY.md). The recovered CCSA-DES adapter at baselines/ccsa_des_sdk uses only the public Python SDK; see [baseline provenance](../baselines/README.md). Formal budgets and resource limits remain provisional.

## 11. Optional binary transport (v0.6.1 preview)

The public methods, return values and submission manifest stay unchanged.
The organizer may select the CDO1 binary codec using --transport binary;
the default is jsonl during compatibility validation. The runtime selects
the codec through CDO_TRANSPORT. Participants must not override this value
or write unrelated output to stdout. Python and C++ SDKs handle framing
automatically. See [binary transport](BINARY_TRANSPORT.md) for the exact
wire format and resource limits. Use the same SDK source as before with
the 0.6.2 runtime images. NumPy is required for Python binary mode.

Transport bytes are engineering diagnostics, not communication score.
The broker's mailbox quota is now based on a common logical float64 payload
size plus 128 bytes per message for either codec, rather than JSON text
size. The per-wire 2 MiB frame limit still applies. Very large batches
may therefore fit in binary mode but not JSONL. Do not compare formal
submissions under different organizer transport policies. All FE, objective,
consensus and logical communication rules are unchanged.

The new tests compare identical submissions and plans; actual performance
and acceptance are recorded in Actions rather than assumed.

## 12. Optional direct channel (V0.6.2 preview)

The organizer may use `--transport binary --channel unix` with Docker. The SDK methods, submission manifests, stdin/stdout logical protocol and scoring stay unchanged. An organizer-controlled launcher connects only the node's private Unix socket and redirects its stdin/stdout before executing the submitted program. This is not permission to connect to other nodes or override the transport. The compatibility default is `--channel stdio`. The direct channel is experimental until its isolation and equivalence tests pass. See [DIRECT_CHANNEL.md](DIRECT_CHANNEL.md).

## 13. Private Codabench pilot (V0.7)

The SDK and manifest remain unchanged. Package the submission directory as an inner ZIP with submission.json at its root, and wrap it in an outer ZIP containing only submission.zip. The V0.7 starting kit includes sample Python/C++ archives and a packaging utility. The organizer's small pilot uses F1, 20 nodes, seed 2026 and 38 FE/node in budget mode; this is not the formal ranking. A private platform upload is approved manually. The platform's ingestion program never executes participant code directly; only the authorized isolated evaluator does. Invalid packages, missing evaluator access or unsuccessful runs have no valid score. See [Codabench pilot guide](CODABENCH_PILOT.md) for deployment and packaging. The standard hosted worker is not yet verified.

Engineering history: V0.6.2 passed the full 3,000,000-FE threshold on F1/CCSA-DES (20 nodes, 3,000,024 actual FEs/node, 2048.14 s; Actions run 47101758984). Larger graphs and MASOIE full-budget tests remain separate requirements.

## 14. Multi-case private pilot (V0.7.1)

The new profile evaluates the same ZIP on F1, F9, F17 and F25 with seeds 2026 and 2027, 38-FE threshold/node, budget mode. Each run is independent and uses the same public SDK. All eight runs must succeed; any failed or missing run invalidates the submission. The organizer returns signed per-run metrics and counters; the scorer verifies them and reports each case's mean fitness, disagreement and mean communication cost over seeds, plus the sum of FEs over seeds. No overall fitness aggregate or official ranking exists in this pilot. The original single-case bundle remains supported. V0.7 passed GitHub-hosted integration (run 47113974039), but actual Codabench Worker deployment remains unverified. See [pilot guide](CODABENCH_PILOT.md).

## 15. Candidate ranking and baseline calibration (V0.8)

The participant SDK, submission package, raw fitness, mean Euclidean
disagreement, FE counters and communication accounting are unchanged.
V0.8 adds an organizer-side experimental scoring analysis. Reference
scales are frozen from independently verified MASOIE and CCSA-DES
results for the same case/seed plan and evaluator revision. The
candidate rule first compares the number of runs missing a provisional
consensus tolerance, then bounded normalized fitness/communication loss,
then residual violation. All case/seed pairs have equal weight. Six
parameter combinations are explored; none is the official contest rule.
The 10,000-FE calibration is exploratory, not the formal 3,000,000-FE
study. The organizer must establish a complete formal reference library,
soft-budget fairness policy, resource feasibility and official scoring
before publishing a leaderboard. See [ranking guide](RANKING_CALIBRATION.md).
