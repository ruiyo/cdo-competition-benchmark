# V0.8.2 私有算法自动优化 / Trusted hosted optimization

## Purpose

The first objective is an actual algorithm code submission that automatically
runs an entire optimization on the Codabench hosted worker and returns measured
fitness, disagreement, FE counts, and logical communication cost. Formal
leaderboards, complete baseline calibration, hidden cases and adversarial
isolation are intentionally not prerequisites for this private development test.

IMPORTANT: this is a trusted-code-only temporary development mode. All agents
are ordinary child processes in the platform's submission container. They
share the container's filesystem and user identity; the SDK limits logical
oracle/neighbor access for cooperative code but is not a security boundary.
Use only organizer-reviewed code; keep the benchmark unpublished, decline
external participation, use the public original dataset, and do not provide
credentials or hidden data. The existing Docker-isolated/signed bridge is
unchanged and remains the route for future untrusted submissions.

## Upload and run (no additional server, image publication, or bridge)

Download the GitHub Actions artifact cdo-hosted-optimization-bundles-v082
from the workflow CDO hosted trusted optimization bundle. Extract the outer
artifact archive, but do not extract the individual ZIPs.

1. Upload CDO_Trusted_Smoke_v082.zip via Benchmarks > Management > Upload.
2. Keep the newly created CDO Private Algorithm Optimization - SMOKE
   benchmark unpublished. The default compute queue and public legacy
   image codalab/codalab-legacy:py37 are configured; code submissions and
   automatic execution are enabled, registration is manual.
3. In My Submissions, upload CCSA_DES_Submission.zip. This is actual
   CCSA-DES source (the previously recovered research reconstruction),
   not a prediction file. It will run F1, 20 nodes, 100 dimensions,
   seed 2026, threshold 10,000 FEs/node. Then submit MASOIE_Submission.zip.
4. Check for Finished, then download prediction_result.zip and
   scoring_result.zip. In the former, evaluation/ contains the final node
   vectors (solutions.csv), raw record, independently validated evaluation,
   per-node FE/counter arrays, profile, submission metadata and node logs.
   In the latter, optimization_report.json and scores.json contain the
   recomputed scores.
5. After a successful short run, import CDO_Trusted_Full_v082.zip as a
   separate private benchmark and submit exactly the same algorithm ZIP.
   F1, 20 nodes, 100 dimensions, seed 2026, threshold 3,000,000 FEs/node,
   budget stopping. The ingestion limit is 5400 seconds and the requested
   platform phase limit is 7200 seconds. These are requested limits, not
   confirmed hosted queue allocations. The platform may reject or cap them.
   Do not attempt to bypass platform quotas. If the platform refuses the
   full-budget job, record its exact error and use the approved queue
   resource limits for the next adaptation.

The source ZIP is independent of the test profile. It has submission.json
and algorithm files at the root. Existing nested submission.zip uploads
from V0.7 also work. Only the existing Python/C++ SDK contract is required.
No new participant-specific API or shell launcher is introduced. The
organization chooses the test case, seed, FE threshold and time limit;
the submission cannot configure these through its manifest.

Example Python package:
    submission.json
    agent.py

Example C++ package:
    submission.json
    agent.cpp
    internal_optimizer.h (if required by that algorithm)

The SDK and C++ dependencies are supplied by the organizer. The source
package is bounded and validated before execution, but validation is not
sandboxing. No extra package installations or arbitrary dependency download
are supported. Python uses vendored NumPy 1.21.6 for the observed CPython
3.7 x86_64 worker, C++ uses C++17, bundled Eigen and nlohmann headers.
The workflow retrieves the pinned original data and packages it offline;
the worker needs no network access to run the algorithms.

## Actual execution

Ingestion uses /app/ingested_program and /app/output. It runs the existing
binary transport over ordinary child process pipes, with the original
Session, objective kernel, neighbor broker and independent scoring. The
Session is created inside its asyncio loop for Python 3.7 compatibility.
All 20 agents execute the submitted code. There is no nested Docker,
special worker endpoint, private registry credential or signature key.
The original soft FE semantics remain: finish the complete iteration,
record actual per-node evaluation counts and overshoot. Successful budget
mode requires every node to reach its threshold and submit its final
solution. A failed/timeout run must not produce a valid score.

The independent scoring program reads /app/input/res/evaluation, verifies
the fixed plan and original data, re-evaluates saved final vectors, checks
the raw per-node FE/communication counters, and only then writes scores.json.
Platform-added metadata and separate original submission mount do not
alter this prediction path. Scores are diagnostic, not official ranks.
This checks cooperative trusted reports, not adversarial tamper resistance.

Seven diagnostic fields: fitness, disagreement, communication_cost_mean,
fes_total, fes_min, fes_max, elapsed_seconds. CDO_OPTIMIZATION_START,
CDO_PROGRESS (every 30 seconds), CDO_OPTIMIZATION_PASS and
CDO_HOSTED_SCORING_PASS are log markers. Progress reports actual FE counts;
they are not a fabricated global convergence trajectory.

## Acceptance

The packaging job creates both complete bundles and four example source
ZIPs (two baselines plus Python/C++ examples). A separate CI matrix
executes both baseline source packages at 10,000 FEs/node in the actual
legacy image, with the documented Codabench /app mount layout, restricted
outer container, no network, read-only program and submission mounts.
It rechecks scoring and rejects missing evaluation results.

CI verifies the legacy runtime and packaging, not official hosted
algorithm execution. The complete 3,000,000-FE profile is provided for
the actual private platform test; it is not claimed to have completed
there until the user supplies the genuine result. One full F1 optimization
does not establish full 28-case or adversarial competition acceptance.

## Rebuild

On the existing GitHub Runner (or a prepared Linux build host):
    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tools/prepare_baselines.py
    python3 -m pip download --only-binary=:all: --platform manylinux2014_x86_64 --python-version 37 --implementation cp --abi cp37m --no-deps --dest work/wheels numpy==1.21.6
    python3 codabench/build_trusted_bundle.py --output work/hosted-bundles --numpy-wheel work/wheels/numpy-1.21.6-cp37-cp37m-*.whl

The builder requires the Linux Eigen and nlohmann development headers.
The source data and reference code are bundled under their prior
provenance. The production isolation, ranking and platform authorization
requirements have not been removed; they are deferred for this strictly
private trusted test.
