# V0.7 private Codabench pilot — organizer and participant deployment

Status: development prototype, not a public competition. Official documentation:
- https://docs.codabench.org/latest/Organizers/Benchmark_Creation/Competition-Design/
- https://docs.codabench.org/latest/Developers_and_Administrators/Submission-Docker-Container-Layout/
- https://docs.codabench.org/v1.31.1/Organizers/Benchmark_Creation/Yaml-Structure/
- https://docs.codabench.org/latest/Organizers/Benchmark_Creation/Competition-Creation-Bundle/

## Why an authorized Worker bridge?

Codabench launches its ingestion/scoring programs in submission containers.
Its public documentation does not guarantee a nested Docker facility or a
custom host socket mount on the default hosted queue. The existing CDO
evaluator requires separate restricted agent containers. Do not fall back
to ordinary processes inside a Codabench submission container, expose a
Docker socket to submissions, or request a privileged participant container.

The prototype uses a narrow administrator-authorized Unix socket. The
Codabench ingestion container forwards a bounded nested ZIP; it never
executes participant code. The host-side bridge uses only the organizer's
fixed plan, isolated Docker backend, binary codec and private per-node Unix
channels. The bridge signs sanitized metrics and counters with Ed25519.
The scorer verifies the signature, policy identity, FE and communication
counters before producing scores.json. No signing key, hidden benchmark
files, solution vectors or raw agent logs go into the participant kit or
platform score payload. The signature is not a standalone anti-replay
mechanism: the platform must always invoke trusted ingestion and prohibit
result-only bypass for this code task. The pilot hides prediction and score
outputs and disables automatic submission execution.

The bridge accepts one job at a time. It is a local, permission-protected
Unix socket, not a public HTTP service. Its directory must be restricted
to an admin and the approved ingestion container's UID/group. Do not mount
this endpoint into node containers. Host operator must provide resource,
queue, access and cancellation supervision. A timeout or lost platform
connection may not immediately cancel the host evaluation; this and
adversarial load/isolation review are unresolved deployment gates.

## Pilot policy

One original public case F1, 20 nodes, 100 dimensions, seed 2026, budget
threshold 38 FEs/node, budget mode. Full-iteration overshoot is retained.
The existing evaluation computes fitness, mean Euclidean disagreement,
mean logical communication cost, total FEs. The four diagnostic columns
are hidden, not an official ranking. No new benchmark, normalized aggregate,
consensus threshold, formal date or ranking is chosen. The private pilot
phase uses a provisional start date, 900-second platform time limit, manual
registration and execution approval. The final competition must set these
explicitly later.

## Generate a deployment bundle

From the repository root, after preparing the original data:
    python3 tools/prepare.py
    python3 tools/audit.py
    docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
    docker build -f docker/agent-cpp.Dockerfile -t cdo-agent-cpp:0.6.2 .
    docker build -f docker/codabench-adapter.Dockerfile -t cdo-codabench-adapter:0.7 .

Generate a persistent deployment-specific Ed25519 key outside the repository
and outside artifacts. Never publish its private component.
    umask 077
    mkdir -p "$HOME/.cdo-pilot"
    openssl genpkey -algorithm Ed25519 -out "$HOME/.cdo-pilot/key.pem"
    openssl pkey -in "$HOME/.cdo-pilot/key.pem" -pubout -out "$HOME/.cdo-pilot/public.pem"
    python3 codabench/build_bundle.py --output work/codabench-bundle --public-key "$HOME/.cdo-pilot/public.pem"

The local image tag is for CI and local development. For actual deployment,
publish an organizer-approved immutable image to a registry supported by
the platform and provide its name/digest with --image. Pass --queue with
an approved queue vhost if necessary. Provide the correct --start value.
CI creates an ephemeral test key, so the CI artifact is an inspection
and test bundle, not a production deployment bundle.

The administrator runs the host bridge from the pinned trusted repository
with the matching private key:
    mkdir -m 700 "$HOME/.cdo-pilot/endpoint"
    python3 codabench/bridge.py --socket "$HOME/.cdo-pilot/endpoint/evaluate.sock" --key "$HOME/.cdo-pilot/key.pem"

The above directory is only an example for local testing. The official
Worker administrator must provision the approved isolated host runtime,
make the endpoint available to the ingestion container at
/run/cdo-pilot/evaluate.sock, and arrange restricted UID/group access.
Do not expose the parent directory containing the private key.
The scorer only needs the public key embedded in its trusted program.

## Private import and participation

After Worker approval, use Codabench Competitions/Management > Upload,
select CDO_Codabench_Private_Pilot_v07.zip, keep it unpublished, and
inspect task/phase/image/queue settings. Confirm code-only behavior and
that the platform invokes the organizer's ingestion and scoring metadata.
The local CI artifact tests the documented layout, not the live import.
Only approve trusted pilot testers. Upload the example outer ZIP from
My Submissions and approve execution. Check scores and logs privately.
Do not publish before hosted execution, security, limits, and formal
ranking are accepted.

Participants create the existing SDK submission directory and package it:
    python3 codabench/package_submission.py examples/rpc_numpy_search my_algorithm.zip

The outer ZIP contains only submission.zip. The inner ZIP contains
submission.json and the source files at its root. Both compressed and
expanded inner archive sizes are capped at 32 MiB, with at most 2048
entries. No links, special files, unsafe paths, duplicate names, or custom
launch commands. The platform's outer extraction is a platform security
boundary, not something this inner archive validator can certify.

## Acceptance

The new CI uses a real hosted GitHub Runner, the same isolated evaluator,
separate ingestion/scoring containers with Codabench's /app directory
layout, and a private Unix socket. It checks safe extraction, signed policy,
bundle structure, exact Python/C++ scores, tampered receipt rejection,
missing bridge failure and invalid ZIP rejection. Only sanitized scores and
ephemeral-public-key bundle are intended for the pilot artifact.

Actual Codabench import, hosted Worker compatibility, image publishing,
queue provisioning, production cancellation, adversarial isolation,
multi-case formal ranking and hidden cases remain separate gates.

## V0.7.1 multi-case private pilot

V0.7 passed real hosted CI on 2026-12-03 ([run 47113974039](https://github.com/ruiyo/cdo-competition-benchmark/actions/runs/47113974039)): Python and C++ produced identical fitness (42182327.86597066), disagreement (16.65), mean communication cost (64), and total FEs (800). Unsafe archive, altered signature receipt, and missing bridge tests passed. This was a platform-layout simulation, not official Codabench import or deployment.

V0.7.1 adds a versioned multi-run receipt. The organizer-selected profile fixes F1, F9, F17 and F25; seeds 2026 and 2027; 38-FE threshold/node; budget stopping; 90-second per-run limit. The same submission is evaluated in all eight case/seed runs. The receipt binds the exact policy, source ZIP digest, algorithm identity, and all per-run metrics and counters. Duplicate, missing, reordered or failed runs invalidate the entire submission. Only complete signed receipts are scored. The scorer independently recomputes per-case arithmetic means of fitness, disagreement and mean logical communication cost across the two seeds, and sums total FEs across seeds. There is no cross-case fitness aggregate, normalization, consensus threshold, or final leaderboard weighting. The sixteen columns are diagnostic and hidden. The previous single-case receipt and bundle remain supported.

Generate the multi-case pilot bundle using the deployment-specific public key:
    python3 codabench/build_bundle.py --profile multi --output work/codabench-multi --public-key "$HOME/.cdo-pilot/public.pem"

The trusted bridge must use the matching plan:
    python3 codabench/bridge.py --socket "$HOME/.cdo-pilot/endpoint/evaluate.sock" --key "$HOME/.cdo-pilot/key.pem" --plan test_plans/codabench_multi_pilot.json

The filename is CDO_Codabench_Multi_Pilot_v071.zip. The multi-case phase allows 1200 seconds for platform execution; the ingestion socket timeout is 1020 seconds (eight per-run limits plus 300 seconds for compile/startup/cleanup). These are pilot limits, not formal competition allocations or guarantees. CI uses temporary keys and the same local adapter image. Do not import an ephemeral-key CI bundle as a production deployment.

The matrix workflow retains the single-case test and runs the multi-case profile with Python, C++, MASOIE and CCSA-DES. It checks exact cross-language conformance, every case/seed and FE count, per-case metrics, archive validation (including case-colliding path components), receipt tampering, missing evaluator, and a submission deliberately failing a later case after succeeding on F1. The two baseline adapters are ordinary ZIP submissions; their different complete-iteration FE overshoots are expected. These short runs are integration tests, not scientific performance comparisons.

The real Codabench queue, trusted endpoint provisioning, registry image, production job identity/replay prevention, cancellation supervision, adversarial isolation review, formal multi-case scoring policy and hidden instances remain deployment gates. No public launch is performed.

## V0.8 follow-up

Hosted V0.7.1 single- and multi-case pilot integration passed in Actions
run 47115735323, with 34 positive runs and all documented negative tests.
V0.8 adds an independent organizer-side reference and candidate ranking
analysis; it deliberately leaves the signed platform receipt and hidden
diagnostic columns unchanged. No official ranking rule is enabled.
See [ranking and calibration](RANKING_CALIBRATION.md). Actual Codabench
Worker deployment and formal ranking remain separate acceptance gates.
