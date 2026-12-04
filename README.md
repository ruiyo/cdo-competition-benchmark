# CDO Competition Benchmark - private hosted optimization v0.8.2

Private engineering repository for the distributed consensus black-box optimization competition. This is the native MPI validation subset of the Phase 1 v0.2 development package; local mailbox-transport fixtures and historical fixture reports are not included.

## Provenance and scope

- Upstream: https://github.com/iamrice/Proposal-for-Competition-on-Black-box-Consensus-based-Distributed-Optimization
- Pinned commit: 35d670dcbdeaeacb41d1a8df3ad111d591eb294e
- Existing cases: F1–F28, all 100-dimensional, with 20, 40, or 81 agents. F29–F36 are not present in the pinned configuration.
- Original matrices, BaseFunction.h and LLSO header are fetched and verified against Git blob hashes. No new problems are generated. The only configuration correction is F11: schewefel → schwefel.
- MASOIE is adapted from Chen et al., IEEE TEVC, DOI 10.1109/TEVC.2024.3380436. The 300-individual population, LLSO search, adaptive interval and external learning formula are retained; MPI request lifetime and neighbor retirement are repaired. Pairwise complete exchanges can differ from the original asynchronous execution schedule.

## Evaluation rules

- Preserve the upstream mean local objective at the average node solution, and mean Euclidean distance to that solution as disagreement.
- Each algorithm send to one neighbor costs 1 + number of individuals sent. Receives are not counted again; engineering-only control handshakes are audited separately. A 300-individual population message costs 301.
- Soft FE budget: complete the current iteration, then check the original stopping conditions. Default 3,000,000 FEs/node; actual FEs and overshoot are recorded. The 6,000 FE setting is for engineering validation only.
- Natural stopping remains enabled by default. Budget-only mode is optional.
- Original 81-node mixing matrix is retained despite not being doubly stochastic.

## Native GitHub Actions verification

The workflow CDO native MPI validation runs on GitHub-hosted Ubuntu 24.04, triggered by changes to source, tools, native tests, or the workflow on main, or manually. No self-hosted cluster is required. It checks all 28 original cases at five points each, runs negative rank-count and MPI communication/retirement probes, validates the soft-budget regression, runs F1/F9/F17/F25/F11 at two seeds, and repeats a case with the same seed to check reproducibility.

Check Actions and download the cdo-phase1-v02-validation artifact. The authoritative gate is work/reports/validation/summary.json: phase1_acceptance_pass must be true. Until it passes, native MPI compatibility is unverified. Even a pass is engineering acceptance, not formal scientific performance validation.

## Run locally (Linux / WSL2)

    sudo apt-get update
    sudo apt-get install -y g++ git openmpi-bin libopenmpi-dev libeigen3-dev python3 python3-numpy
    bash run_phase1.sh --profile representative --max-fes 6000 --repeats 2 --timeout 900

The pipeline fetches the exact upstream version, prepares an isolated patched copy, audits data, builds native binaries, and runs the test suite. The original checkout is never changed. Use --profile full for all 28 cases. Reports contain logs, JSON and CSV metrics, actual node FE counts, final node solutions, and independent score checks.

## Standard competition interface (draft v0.3)

The phase 1 native regression passed on GitHub Actions (18/18 runs). The next stage is algorithm-independent interfaces, not adding another hard-coded baseline. See [interface specification](docs/INTERFACE_SPEC.md). The new generic CLI is `python3 tools/competition.py` with `catalog`, `build`, `test`, and `evaluate` commands. The two sample submission manifests and a shared test plan exercise the interface without MASOIE assumptions. See the `CDO standard interface validation` workflow for verification; do not claim a pass before its acceptance checks finish.

## Isolated agent prototype (v0.4)

The v0.3 standard interface and native regression passed on GitHub Actions. V0.4 adds an organizer-owned JSONL oracle/message broker, Python SDK and per-node Docker backend. Read the [Participant Technical Guide](docs/PARTICIPANT_GUIDE.md) ([中文快速入门](docs/PARTICIPANT_GUIDE_ZH.md)) before writing an agent. This is a development contract, not a released contest. The explicit process backend is trusted-only. The Docker backend is a limited prototype and requires additional security and resource review before public submissions. Consult the isolated-agent Actions acceptance report for actual verification.

## Multilingual SDK prototype (v0.5)

V0.4 passed the trusted-process and 20-node Docker acceptance suite. V0.5 retains the same JSONL protocol and adds [C++17 SDK](docs/CPP_SDK.md), NumPy 2.2.6 in the Python image, and restricted C++ compilation. Both language runtimes use the same dataset, test plan, oracle, message broker and independent scorer. See [participant guide](docs/PARTICIPANT_GUIDE.md) and [Chinese quick start](docs/PARTICIPANT_GUIDE_ZH.md). The MASOIE adapter is an ordinary C++ submission; see [baseline provenance](baselines/README.md). V0.5 passed its 23-run multilingual engineering acceptance suite. See the subsequent resource-validation section for the recovered CCSA-DES implementation.

## Recovered CCSA-DES and resource validation (v0.6 preview)

The historical v3 CCSA-DES research reconstruction is preserved byte-for-byte in the
baseline reference directory. Its node-local SDK adapter uses the same evaluator and
broker as other submissions. The new workflow checks source replay and all 28
original cases against the unchanged row oracle, and measures 20/40/81-node Docker
runs, increasing FE budgets, and timeout/memory/frame rejection.
See [resource study](docs/RESOURCE_STUDY.md) and Actions. Full 3,000,000-FE
performance is not measured. The v0.6.1 images and public JSONL contract are unchanged.

## High-performance transport (v0.6.1 preview)

V0.6 passed the CCSA-DES reconstruction replay, numerical oracle comparison and
20/40/81-node Docker resource tests. V0.6.1 adds a binary float64 array codec
under the unchanged public SDK API. JSONL remains the compatibility default;
the organizer selects --transport binary for binary execution. Do not claim
performance gains or formal-budget completion before the new Actions results.
See [binary transport and budget study](docs/BINARY_TRANSPORT.md).

## Direct-channel optimization (v0.6.2 preview)

V0.6.1 passed all six workflows and all 25 matched codec pairs. The 100,000-FE
per-node CCSA-DES F1 run (20 nodes) passed at 100,104 actual FEs/node in
146.04 seconds (13,709 FE/s aggregate). The 1,000,000- and 3,000,000-FE
jobs were skipped: the measured runtime gate was not satisfied.

V0.6.2 preserves the SDK and introduces an optional Docker-only private
Unix socket channel, plus cached dimension-dependent oracle coefficients.
The new channel is not yet accepted until the new workflow passes.
See [channel validation and measured history](docs/DIRECT_CHANNEL.md).
The earlier stdio/JSONL paths remain compatibility defaults.

## V0.6.2 engineering acceptance and V0.7 pilot

The fixed V0.6.2 workflows passed in Actions run 47101758984: the
20-node F1 CCSA-DES test completed 3,000,024 FEs/node in 2048.14 seconds.
This is one case and one research baseline, not complete competition
feasibility. V0.7 adds a Codabench V2 bundle generator, nested-ZIP
submission validator, organizer-controlled Unix evaluation bridge,
signed score receipt and separate ingestion/scoring programs. The
pilot uses a small original F1 test, manual approval and a hidden
diagnostic leaderboard. See [Codabench pilot guide](docs/CODABENCH_PILOT.md).
An approved Worker bridge and registry image are required; no default
hosted queue or public platform deployment has been verified.

## V0.7.1 multi-case private integration

V0.7's hosted platform-layout integration passed in Actions run 47113974039.
V0.7.1 adds F1/F9/F17/F25 with two fixed seeds, complete signed
multi-run receipts, per-case diagnostic summaries and backward-compatible
single-case operation. The hosted matrix tests both SDK languages and both
baseline adapters through the same platform route. No cross-case fitness
ranking or official hidden dataset has been selected.

See [pilot deployment and submission guide](docs/CODABENCH_PILOT.md).
The actual Codabench deployment still requires an approved Worker endpoint
and image. The original evaluator and participant SDK are unchanged.

## V0.8 candidate scoring and baseline calibration

V0.7.1 passed hosted single- and multi-case integration (Actions run
47115735323): 34 positive runs, including 16 baseline runs, and the
archive, altered-receipt, incomplete-run and missing-bridge negative
tests. Actual Codabench deployment is still not verified.

V0.8 adds an organizer-side ranking study independent of the platform.
The first calibration is 4 original cases x 3 seeds x 2 baseline adapters
at a 10,000-FE/node threshold (24 runs). It is not a formal-budget study.
The formal plan covers all 28 original cases, 3 fixed seeds, 3,000,000
FEs/node, for 168 baseline runs. The initial formal shard is MASOIE F1,
seed 2026, conditional on the actual 100,000-FE throughput gate.
Other formal shards use explicit workflow dispatch; no mass full-budget
job is triggered. Candidate rankings never alter the SDK evaluator,
Codabench diagnostic scores, or official contest policy.

See [ranking and calibration guide](docs/RANKING_CALIBRATION.md).

## V0.8.1 official deployment preflight

V0.8 calibration passed all 24 runs, independent report verification and six
candidate rankings (Actions 47246023053). MASOIE F1/seed 2026 completed
3,000,300 FEs/node in 747.01 seconds (Actions 47246023019), complementing
the earlier CCSA-DES F1 full-budget test. The formal study matrix remains
incomplete.

The deployment track now takes priority in parallel. A standalone
result-only Worker probe uses the official default image/queue, measures
visible resources and fixed local IPC, and never executes participant code.
Build with codabench/build_probe_bundle.py; see
[deployment runbook](docs/CODABENCH_DEPLOYMENT.md). The GitHub preflight
builds and checks the probe and adapter without publishing images.
Actual official platform import, worker report and approved evaluator
endpoint still require the organizer's authenticated account and service
operator. No public launch has taken place.

## Remaining stages

1. Validate the calibration and independent ranking workflows; collect
   actual results, not synthetic test fixtures.
2. Accumulate complete formal baseline shards under a frozen evaluator
   revision and assess consensus tolerance and ranking sensitivity.
3. Provision an approved Codabench Worker and verify actual private import.
4. Finalize formal scoring, resource limits, hidden datasets and security.
5. Publish the competition only after acceptance.

The original objective, soft FE budget and logical communication cost
are unchanged. The candidate policies do not establish official ranks.

## V0.8.2 immediate hosted optimization path

Following the successful official worker probe, the private development goal is now actual source upload, optimization and automatic scores. The new trusted-process pilot uses the default hosted queue and the public legacy Python 3.7 image, with offline dependencies. Two complete bundles select 10,000 and 3,000,000 FE/node on F1, and both accept ordinary SDK Python/C++ algorithm ZIPs. This mode is for organizer-reviewed code only; it is not an adversarial sandbox and must remain unpublished. No official ranking or hidden data is used. See [private hosted optimization](docs/HOSTED_TRUSTED_OPTIMIZATION.md). The existing isolated bridge remains unchanged. CI runs actual baseline optimizations in the legacy image; actual hosted algorithm execution remains to be verified.
