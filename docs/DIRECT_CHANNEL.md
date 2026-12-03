# V0.6.2 direct channel — engineering specification

Status: development preview; new implementation awaits hosted acceptance.

## Measured history

V0.6.1 commit 220b719da530f076358317e215dc511a6047ca10:
[Actions run 47088206725](https://github.com/ruiyo/cdo-competition-benchmark/actions/runs/47088206725).
All six workflows passed. Twenty-five codec pairs matched exact solutions,
scores, FE and communication counters. The CCSA-DES F1 20-node 8600-FE
run took 46.01 s (JSONL) vs 20.04 s (binary); the MASOIE 3300-actual-FE
run took 14.17 s vs 5.79 s. Binary is not smaller on every workload:
the small integer-valued conformance vectors compress well in JSON text.

The CCSA-DES F1 seed 2026 100,000-FE budget produced 100,104 FEs per node,
2,002,080 aggregate FEs, 146.038597305 s wall time, 13,709.2524644 FE/s.
The actual Runner reported nproc=1 and 7.7 GiB memory. Total wire bytes
were 1,770,374,155. The run profile recorded oracle time 56.92 s,
binary decoding 14.61 s, binary encoding 11.48 s, and evaluator CPU
time 65.12 s. These cumulative timings are not a mutually exclusive
breakdown of wall time. The 1m projection was 1458.87 s before the 1.5
safety factor, so the 1800 s gate was not met. The 1m and 3m jobs were
skipped. Neither is a completed full-budget experiment.

## Channel architecture

The existing binary codec still carries exactly the same messages.
The default channel remains stdio through the Docker CLI. With
--channel unix, the organizer creates a private temporary directory
and one independent listener per node. Only that node's endpoint
directory is mounted read-only at /run/cdo in its container.
The fixed organizer image's socket-launcher connects to agent.sock,
redirects stdin/stdout, and execs the normal Python or C++ agent.
No change to participant source, protocol, API, or manifest is required.

The broker binds identity to the accepted endpoint, accepts only one
connection per node, closes its listener after the first connection,
and uses the existing request validation, FE accounting, neighbor
rules and independent scorer. The container still has --network none,
private IPC, non-root UID, read-only submission, no private benchmark
mount, dropped capabilities and existing resource limits. Failed launch,
malformed frame, illegal communication, missing solution or timeout
invalidates the run. Cleanup closes endpoints, removes containers and
deletes the temporary directories. Stdio remains supported.

The socket mount intentionally enables a narrow host-evaluator endpoint.
This is an experimental isolation boundary, not a security certification.
The endpoint must not expose any other host socket, data directory or
Docker socket. Do not enable the channel for the trusted process backend.
Formal deployment requires further adversarial security review and a
single organizer-selected channel/codec for all comparable submissions.

## Oracle optimization

Immutable dimension-dependent coefficients are cached with a bounded LRU
cache. All objective formulas, operation ordering and original mutable
coordinate transformation are preserved. The test compares the new kernel
with the archived V0.6.1 kernel exactly on the same 14,336 evaluations
covering 28 cases, in addition to the independent row oracle. This is
engineering equivalence, not proof of optimization performance.

## Hosted validation

The existing six workflows are retained. The binary workflow adds:
- five matched binary stdio/Unix pairs: CCSA-DES F1/F9/F17 short runs,
  CCSA-DES F1 8600-FE run, and MASOIE F1 full-population exchange;
- exact final solution hashes, scores, counters and request operation counts;
- a single-endpoint isolation/reconnect probe, with scalar neighbor traffic;
- four negative cases (malformed frame, forbidden Python/C++ communication,
  and timeout) plus container cleanup;
- a 100k F1 binary stdio/Unix paired experiment on the same runner.

The new profile field channel identifies the channel. Channel performance
is measured, not assumed. The 100k gate uses the actual Unix run, with the
existing 1.5 safety factor and 1800 s projection limit. The 1m gate uses the
unchanged 3600 s limit for projected 3m runtime. The original test plans
and timeouts remain. Larger budgets execute only if eligible; a skipped
job is not a pass. No arbitrary threshold relaxation.

## Reproduce

    docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_long.json --output work/stdio-demo --transport binary --channel stdio
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_long.json --output work/unix-demo --transport binary --channel unix
    python3 tools/compare_channels.py --stdio work/stdio-demo --unix work/unix-demo --output work/channel-comparison.json

All output folders must be new/empty. The public Codabench deployment
and formal competition budgets are not established by this prototype.

## V0.6.2 measured results and CI repair

Run 47097261349 passed 25 codec pairs, five short channel pairs, endpoint
isolation and all four Unix negative tests. The 100k paired run completed
2,002,080 FEs with exact results: stdio 112.107 s, Unix 40.648 s (2.758x,
49,254 FE/s). The larger stages were skipped because the budget-gate
script contained an unterminated string literal, not because of a
performance shortfall. The multilingual run 47097261397 passed its
23 positive runs and numerical/accounting checks, but its final container
absence assertion failed. The hotfix repairs the gate, adds syntax and
budget regression tests and verifies removal of exact owned containers
with bounded retries after reaping their CLI processes. It does not weaken
any gate or change the evaluator. Re-run hosted acceptance before marking
the release complete. Based on the measured 100k report, the 1m projection
is 406.06 s (609.09 s with safety factor), below the 1800 s gate; the
1m and 3m experiments themselves have not been completed.

## Fixed release acceptance (2026-12-03)

Actions run 47101758984 at b183157ff69f8b41d70dbbca7871d3d7254e9a8e passed all four jobs and all five triggered workflows. F1/CCSA-DES, 20 nodes, seed 2026:

| Requested FEs/node | Actual FEs/node | Wall seconds | Aggregate FE/s | Fitness | Disagreement |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 100,000 | 100,104 | 50.266 | 39,829.67 | 45,418,119.3626 | 2.129485e-8 |
| 1,000,000 | 1,000,008 | 494.060 | 40,481.25 | 41,344,771.7114 | 8.493737e-10 |
| 3,000,000 | 3,000,024 | 2048.139 | 29,295.12 | 4,659.411704 | 7.213883e-11 |

All three stages are actual independent runs, not checkpoints or a convergence trajectory. Full-budget feasibility is demonstrated only for this case and baseline. Artifacts 15716871346, 15718870417, 15720594891 record the actual reports. V0.7 can begin private platform integration, while other full-budget runs and adversarial review remain outstanding.
