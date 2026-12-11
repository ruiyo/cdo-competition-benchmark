# Current 2026-12-11 hosted competition configuration

This section supersedes the earlier V0.8.1 probe instructions for the current 28-function Validation and Test release. The old probe remains useful as a historical Worker diagnostic, not as the formal competition bundle.

- One algorithm ZIP upload creates 28 child Tasks, one per function F1-F28.
- Each Task runs two fixed seeds sequentially; the per-function score is their mean Fitness.
- Phase limit: 10,800 seconds (3 hours); internal evaluation budget: 10,740 seconds; result packaging reserve: 60 seconds.
- FE: 3,000,000 per node with 3,000 soft overrun.
- Consensus: sum mode, strict total disagreement < 1e-8, three consecutive complete checks.
- Codabench live leaderboard: one shared mean_fitness column expanded under each of the 28 Task labels. Overall Average Rank is computed by the organizer from the root-submission Phase API JSON; do not use native avg_rank for the task-specific scores.
- All children use the same default queue; do not configure a dedicated queue.
- Validation uses public CDO-2025 F1-F28; Test uses frozen private 28-instance data.
- Both competition pages and aggregate leaderboards are public-facing, but source files, task inputs, prediction outputs, detailed scoring and hidden Test data remain private.

**Publication caveat:** Codabench's V2 bundle importer does not map the competition-level published field. After importing each bundle, the organizer must enable Publish in Edit → Details. The bundle enables registration auto-approval and a visible aggregate leaderboard, but cannot complete this final publication toggle itself.

**Execution-cap caveat:** the default Worker server-side MAX_EXECUTION_TIME_LIMIT must be at least 10,800 seconds. The Phase YAML cannot override a lower server cap. Confirm the actual value with the platform administrator and verify it with a live default-queue acceptance submission. Do not assume the 3-hour limit is effective solely because it appears in competition.yaml.

# V0.8.1 Codabench 部署手册 / Deployment runbook

Status: deployment preflight. A private engineering probe is not the
released competition. The actual Codabench account, platform import,
hosted queue and evaluation endpoint have not yet been verified.

## 1. Stage A: real default-queue probe

Use the existing official Codabench service at https://www.codabench.org/.
There is no need to install a Codabench server, SLURM, Docker Desktop,
or an additional compute cluster for this stage.

Obtain the two ZIP files from the private GitHub Actions artifact
cdo-deployment-preflight-v0811 (probe/ directory), or generate them:
    
    python3 codabench/build_probe_bundle.py --output work/deployment/probe

1. Sign into the organizer's Codabench account. In Benchmarks > Management,
   choose Upload. Upload CDO_Worker_Probe_v0811.zip as a complete ZIP.
2. Open the created competition. In Edit > Details, verify Publish is
   unchecked, registration is manual, and the queue and image use platform
   defaults. Do not publish this diagnostic benchmark.
3. In Phases verify the private phase is active, has its single task, and
   accepts results only. Execution limit is 120 seconds; this is a
   requested test limit, not proof of a platform maximum.
4. As organizer (or an explicitly approved tester), open My Submissions.
   Upload the separate CDO_Probe_Submission.zip. Do not upload the competition
   ZIP here. This submission contains only a fixed marker, no executable code.
5. Inspect submission status and logs. In the completed submission's output
   download the scoring output archive and locate worker_report.json;
   if output download is unavailable, retrieve the CDO_WORKER_PROBE_PASS
   log line as organizer. Retain the benchmark URL, submission ID, queue,
   selected image, report, and any platform error.
6. A local test or successful import alone is not a hosted-worker pass.
   Record actual platform execution and score output.

The probe uses the documented result-only scoring layout /app/input/res
and /app/output, with no ingestion program. It executes only an organizer
Python script and a constant child command. It reads standard cgroup and
resource-limit fields, counts visible CPUs, and uses a local socketpair.
It checks only existence/type of the approved bridge endpoint, without
connecting. It does not enumerate host files, inspect credentials, dump
environment variables, launch nested Docker, test namespace escapes, or
execute code from the submitted ZIP.

Report values: null in JSON or -1 in score columns means unknown/unlimited,
not zero resources. Visible CPU affinity, cgroup quota, memory and PID
limits may be incomplete or constrained by parent cgroups. Tool presence
(g++, OpenSSL, MPI) does not certify compilation or runtime compatibility.
A working socketpair/child process does not establish node isolation.
The scoring-container probe is not a test of ingestion-container mounts.
Bridge path absent is expected on an unmodified default worker, not a
reason to bypass isolation.

## 2. Stage B: administrator-approved worker integration

Contact the service team using https://docs.codabench.org/latest/contact-us/
and request:
- approved CPU queue and actual CPU, RAM, PID, timeout, concurrency and
  storage limits; allowed workload and quota for long experiments;
- supported container image registry and authentication for private images;
- whether an approved narrow Unix socket mount is possible exclusively for
  this competition's trusted ingestion container;
- whether the operator can run a trusted CDO bridge and dedicated Docker
  isolated agent runtime on the assigned worker, including supervision of
  timeout, disconnect and resource cleanup.

Do not request privileged participant containers or a mounted Docker socket.
Do not assume the standard queue can run the existing Docker backend.
If the narrow bridge is unsupported, obtain explicit approval for an
alternative isolated backend or dedicated queue before implementation.
Never silently replace independent isolation with ordinary host processes.

## 3. Stage C: images and a deployment-specific bundle

The preflight workflow builds and inspects the existing adapter image
without publishing. Repository and package visibility must remain private
unless the owner separately authorizes release. After the service operator
confirms registry access, the authorized maintainer may push the approved
adapter image and provide its registry digest to build_bundle.py --image.
The worker-side Python and C++ images must also be installed on the
approved host. No image should include hidden data or signing keys.

Example for an authorized operator on an approved registry, not an
instruction to make any package public:
    
    docker build -f docker/codabench-adapter.Dockerfile -t cdo-codabench-adapter:0.8.1 .
    docker tag cdo-codabench-adapter:0.8.1 ghcr.io/ruiyo/cdo-codabench-adapter:0.8.1
    docker push ghcr.io/ruiyo/cdo-codabench-adapter:0.8.1

Authenticate through the registry's approved mechanism. Keep tokens out of
source, CI logs, bundle and chat. Verify the package visibility and worker
pull access, and retrieve the actual registry digest after publication.
A local image ID is not a registry digest.

The approved host operator checks out the pinned trusted repository,
runs tools/prepare.py and tools/audit.py, builds both agent runtime
images using the existing Dockerfiles, and creates a persistent Ed25519
signing key outside the repository with owner-only permissions. See
CODABENCH_PILOT.md for the exact commands and bridge launch. The key
must never be stored in the platform bundle or artifact.

Generate a single-case bundle on the trusted organizer machine with the
matching public key, approved adapter registry digest, and queue vhost:

    python3 codabench/build_bundle.py --profile single --output work/deployment/pilot --public-key /approved/keydir/public.pem --image APPROVED_IMAGE_AT_DIGEST --queue APPROVED_QUEUE_VHOST

The uppercase values and path are placeholders supplied by the operator.
The queue is its vhost, not its display name. If the operator approves
the default queue explicitly, omit --queue. Never upload the old CI
pilot bundle using an ephemeral private key that no longer exists.

Run the bridge on the approved host under its dedicated service account,
using test_plans/codabench_pilot.json and the matching persistent key.
Only mount the endpoint directory at /run/cdo-pilot in the trusted
ingestion container, not into node containers or scoring. Verify the
UID/group and permissions with the operator. No Docker socket is exposed
to submissions. Keep the bridge's network exposure local. The current
bridge still needs production cancellation, workload authorization,
job identity/replay prevention and adversarial review.

Import the generated CDO_Codabench_Private_Pilot_v07.zip as a separate
unpublished competition (do not overwrite the probe). Check the phase,
approved queue, image, hidden diagnostics, code-submission mode, manual
approval and endpoint. Upload rpc_numpy_search.zip and rpc_cpp_search.zip.
Authorize execution manually. Expected F1/20-node/38-FE interface results
from the verified GitHub pilot: each node 40 actual FEs; total 800;
fitness 42182327.86597066; disagreement 16.65; logical communication
cost mean 64. Use numerical tolerances when comparing different workers.
Any failure or missing bridge must yield no valid score.

## 4. Stage D: scale and release gates

After the private single-case platform test passes, generate the matching
multi profile and run the two language examples and both baseline adapters.
The existing multi profile uses F1/F9/F17/F25, seeds 2026/2027,
38 FE/node, 8 runs per submission. This is interface validation only.
Then develop a resource-approved 10,000-FE platform profile and a formal
budget shard. Do not raise the pilot's timeout/budget limits silently.
Record actual 20/40/81-node resource use and failure handling. Keep
the candidate ranking outside the platform until official scoring is frozen.

Run the 168 formal baseline studies in parallel with platform integration,
using the V0.8 sharded plan and a frozen evaluator/runtime. Do not make them
a prerequisite for the private environment probe. Formal publication
remains gated on actual hosted execution, resource allocation, hidden
instances, bounded overshoot policy, scoring policy and isolation review.

## Official documentation

- https://docs.codabench.org/latest/Organizers/Benchmark_Creation/Getting-started-with-Codabench/
- https://docs.codabench.org/latest/Organizers/Benchmark_Creation/Yaml-Structure/
- https://docs.codabench.org/latest/Developers_and_Administrators/Submission-Docker-Container-Layout/
- https://docs.codabench.org/latest/contact-us/

The preflight artifacts are created by GitHub-hosted CI, not by official
Codabench. Actual account operations require the organizer's authenticated
session. No production deployment, image publication, or public release
is implied by this commit.


## V0.8.1.1 actual platform input-layout correction

The organizer's first real submission reached /app/program/worker_probe.py
but failed at the exact singleton input-directory check. The current
upstream worker implementation (compute_worker/compute_worker.py,
_copy_submission_to_input_res and push_output) exposes /app/ingested_program
and copies submission files into /app/input/res for compatibility. Its
prediction output can include the worker-generated metadata file. The old
checker did not accommodate those layouts. The exact actual directory
entries from the failed submission are not known.

The fixed checker prefers the separate original submission mount if
the marker is present and otherwise checks the compatibility result path.
It allows only the exact marker and an optional regular metadata file,
never parses metadata or executes submitted code, and rejects invalid
original submissions without falling back to a stale result marker.
The CDO_PROBE_INPUT_LAYOUT log records bounded directory entry names;
worker_report.json records the probe revision and selected input root.

For an already created private competition, upload
CDO_Worker_Probe_Scoring_v0811.zip under Resources > Datasets and
Programs as Scoring Program. In Resources > Tasks, edit the active
Worker capability report task and select the new program. Save/update
and submit the unchanged CDO_Probe_Submission.zip as a fresh submission.
If a new task is created instead, attach it to the existing phase.
Do not upload the scoring ZIP as a participant submission. The full
CDO_Worker_Probe_v0811.zip is only for a new competition.

Local verification: five valid layouts and five rejected input cases
passed. The real official rerun is still required; a successful launch
does not establish isolated-agent compatibility or official deployment.


## Actual hosted probe acceptance — 2026-12-04

The organizer supplied the genuine scoring_result.zip and
prediction_result.zip for successful submission 1082265 in the private
probe competition. This is user-provided platform evidence, not an
independently authenticated API query. The scoring output includes
worker_report.json, scores.json and worker metadata. Probe revision
0.8.1.1, exitCode 0, elapsedTime 2.0772807598114014 seconds, probe_ok 1.
The selected marker directory was /app/ingested_program; no metadata was
present there. The prediction archive contained only metadata. This
confirms the new layout on the successful submission; the exact entries
of the earlier failed submission were not recorded.

Observed scoring container: Linux x86_64, Python 3.7.3, 6 visible logical
CPUs and affinity count 6, 13,958 visible PID limit, 45,952.078125 MiB
free in /tmp, RLIMIT_NOFILE soft/hard 1,048,576. CPU quota and memory limit
were not detected (null in report, -1 in scores); these are unknown, not
guaranteed/unlimited resources. g++ and openssl found on PATH; MPI absent.
Local Unix socketpair and constant child process both passed. No approved
bridge socket at /run/cdo-pilot/evaluate.sock in this scoring container.
Ingestion mount availability, compiler version, Ed25519, nested container
execution, per-node isolation and actual optimization were not tested.

GitHub deployment preflight run 47286081967 also passed ten marker
compatibility tests, the restricted legacy-image run and adapter-image
build. Private pilot regression run 47286081926 completed successfully.
Those CI tests do not substitute for live algorithm evaluation.

Stage A (real platform import, scheduling, trusted scoring execution and
score upload) is accepted. Stages B/C remain blocked pending service
operator approval of an isolated evaluation backend and actual resource
limits. Do not interpret a missing bridge in the scoring container as a
definitive test of the ingestion mount; the design intentionally does not
mount the bridge into scoring. Do not execute arbitrary participant code
in unrestricted child processes. The legacy Python version is not the
existing Python 3.12 evaluator runtime. An approved modern image is needed.
No further environment-marker submissions are required for Stage A.

Recommended next action: request an approved hosted queue and narrow
ingestion-only evaluator endpoint, clarify image registry access and
CPU/RAM/timeout limits, then run a trusted code-submission smoke test and
the isolated F1 interface pilot. The organizer need not provision a
cluster merely to complete this approval request. If hosted endpoint
support is unavailable, evaluate an operator-approved in-container
sandbox as a separate compatibility backend, with explicit isolation
and numerical/performance equivalence tests. The existing native Docker
backend is not assumed to work inside the ordinary submission container.
No public issue, email, image publication or permission change has been
performed by recording these results.

## V0.8.2 prioritized deployment adjustment

The organizer chose to prioritize actual automatic optimization before production-level standards. A separate unpublished trusted-code-only mode runs ordinary SDK agent subprocesses within the existing worker, with bundled offline dependencies for the observed legacy image. It does not need the approved bridge for these cooperative tests. See [private hosted optimization](HOSTED_TRUSTED_OPTIMIZATION.md). This explicitly defers adversarial isolation and official rankings rather than certifying them. Only public data and organizer-owned/reviewed submissions are permitted. The existing isolated deployment route is retained for later external participants.


## Bridge request protocol v2 — 2026-12-09

The Bridge now uses a two-frame request (metadata plus submission bytes). It
validates a timestamped one-time nonce, policy digest, payload digest/length,
and a deterministic job ID derived from the policy and submission digests.
Nonces are retained in an owner-only replay cache across Bridge restarts, and
successful signed receipts are cached in the same job store so an identical
retry does not rerun the optimizer; identical code under the same policy is
therefore the same evaluation, not a new stochastic trial.
Linux `SO_PEERCRED` UID/GID checks are required in hidden-private mode. The
Bridge uses a threaded Unix server so an administrator cancellation request
can be processed while an evaluation is active; the default evaluation
concurrency remains one, and cancelled Docker process groups are cleaned up by
the runner. `codabench/cancel_bridge_job.py` is the administrator-side cancel
client.

Before deployment, the operator must determine the host UID/GID presented by
the approved ingestion container and start the Bridge with matching
`--allowed-uid` and `--allowed-gid`. The job cache directory must be owner-only
and outside the public repository. The current Codabench adapter does not yet
receive a verified platform cancellation callback; the cancel client is an
available operator hook, not proof that platform-level cancellation is wired.
The real Worker must pass a live UID/GID, replay, retry, cancel and resource
acceptance test before public registration.

## Deployment hardening: private host permissions

The organizer may run with umask 077. The isolated runner explicitly sets
only staged submission directories and per-node socket bind directories to
0755 (socket 0666 in its single-node mount). The parent temporary roots stay
0700; the submission does not receive any private dataset path or other node
mount. Regression CI exercises hidden Docker execution with umask 077.
Failed evaluations emit a fixed diagnostic category for private operational
logs; no raw agent messages are returned to the platform.

For hidden Bridge mode use a dedicated, non-symlink endpoint directory owned
by the service account. If ingestion runs under a distinct host UID, the
endpoint directory must have the approved ingestion GID and group traversal
permission (e.g. 0750). No group write or other-user access is allowed. The
service account must be able to assign that GID; the socket is explicitly
assigned to it with mode 0660. This checks filesystem configuration, not the
actual container-to-host mapping; verify the approved ingestion peer on the
real Worker. Only mount the endpoint directory into the trusted ingestion
container, never into agents or scoring.

Hidden bundle output and optional policy output must be in owner-only
out-of-repository directories; new archives are created atomically with mode
0600. Do not upload the full hidden bundle as a public artifact: it includes
private policy information for trusted ingestion/scoring. Use a persistent
organizer key pair and distribute only the Starting Kit to participants.


## Corrected 28-Task leaderboard and overall ranking

Codabench expands every configured leaderboard column for every Task. The formal bundle therefore configures one shared Mean Fitness column (key mean_fitness, index 0, ascending, precision 8). The 28 Tasks F1-F28 each contribute one score, producing 28 visible per-function Fitness cells without the former n/a cross-product.

The native avg_rank computation is deliberately not used: it aggregates same-index scores across Tasks, which would sum raw Fitness values from different functions. The organizer obtains the root-submission API response from:

    /api/phases/PHASE_ID/get_leaderboard/?page_size=all

The private organizer repository provides scripts/rank_codabench_leaderboard.py to join all 28 Task scores under each root submission, rank submissions independently within each function using fractional average ties, and average the 28 ranks. Incomplete submissions are excluded until all 28 Task scores are present. The generated overall-ranking CSV/JSON is reviewed and published separately; it is not automatically written back into the live Codabench leaderboard.
