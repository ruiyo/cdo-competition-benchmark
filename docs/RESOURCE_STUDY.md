# V0.6 preview — resource and throughput validation

## Scope

Engineering performance, not optimization quality. Dataset, FE accounting,
communication accounting, final scorer, protocol and v0.6.1 images remain unchanged.
The organizer uses a float64 vectorized batch kernel, compared against the
independent unchanged row oracle.

## Acceptance plan

| Study | Cases | Seeds | FE threshold/node | Backend |
| --- | --- | --- | ---: | --- |
| CCSA SDK conformance | F1/F9/F17/F25/F11 | 2026,2027 | 173 | process |
| Archived source replay | F1/F9/F25/F11 | 2026 | 344 | process |
| Container scale | F1/F9/F17 | 2026 | 173 | Docker |
| Medium budget | F1 | 2026 | 1720 | Docker |
| Longer engineering budget | F1 | 2026 | 8600 | Docker |
| Resource rejection | F1 | 2026 | 1 | Docker |

The 173-FE threshold exercises two 172-FE rounds: actual 344 FEs/node.
The replay budget aligns to two rounds so the archived hard-budget semantics
do not truncate the round. Medium and longer tests use 10 and 50 rounds.
No official 3,000,000-FE run is triggered. CCSA uses 34-offspring batches
and two small neighbor messages per round; its throughput is not transferable
to MASOIE or other submission workloads.

## Profile fields

- wall_seconds: elapsed organizer-side run including setup, evaluation and cleanup.
- fes_total / evaluations_per_wall_second: actual accepted local evaluations and aggregate end-to-end throughput.
- organizer_cpu_seconds: evaluator process only, excluding agent processes.
- oracle_compute_seconds: accumulated time inside local oracle calls, not all request handling.
- json_decode_seconds / json_encode_seconds: synchronous server parsing and serialization.
- request_bytes / response_bytes: JSONL transport bytes, not ranking communication cost.
- max_queued_payload_bytes: peak serialized queued payload, not heap or aggregate container memory.
- min_host_mem_available_kib: sampled Linux host MemAvailable, not a per-container measurement.
- organizer_peak_rss_kib_since_process_start: Linux process high-water mark, cumulative across the invocation.

The resource summary contains per-run CSV/JSON, runner environment, negative
checks, and an explicitly illustrative linear extrapolation from the longer F1
CCSA run. It is not a measured formal-budget runtime or a Codabench feasibility
claim.

## Local execution

    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tests/batch_oracle_check.py --dataset work/patched/Benchmarks --output work/oracle-check.json
    docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_short.json --output work/resource-reports/scale
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_medium.json --output work/resource-reports/medium
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_long.json --output work/resource-reports/long

Run the Actions workflow for the complete negative-test and acceptance report.
Check capacity before isolated workloads on shared hosts. An 81-node test can
expose resource limits; do not describe it as passed before completion.

## Remaining gates

Full-budget experiments, larger population exchanges, resource-aware
concurrency, reproducible per-container monitoring, Codabench restrictions
and adversarial isolation review. No ranking rule or formal resource limit
has been changed.

## V0.6.1 follow-up

The V0.6 resource study passed all five Docker configurations; the earlier
20-node F1/8600-FE run measured 31.41 seconds and about 426 MB combined
transport traffic. These are historical measurements, not V0.6.1 results.
See [BINARY_TRANSPORT.md](BINARY_TRANSPORT.md) for the paired transport
study and staged full-budget tests. New profile records separately report
binary_decode_seconds, binary_encode_seconds and transport.

## V0.6.1 measured results and V0.6.2 follow-up

The 20-node CCSA-DES binary 100k run passed at 100,104 FEs/node in 146.04s. The measured oracle time was 56.92s, binary decoding 14.61s, encoding 11.48s. These are cumulative component times, not a mutually exclusive wall-time breakdown. The 1m and 3m gates did not run. V0.6.2 profiles the optional direct channel and caches immutable oracle coefficients; the original scorer, FE and communication rules are unchanged. See [DIRECT_CHANNEL.md](DIRECT_CHANNEL.md).

## Scheduled development pressure study

codabench/run_scale_study.py executes the original complete-round SDK
baselines through the same scheduled, signed evaluator used by the Bridge.
It supports representative public or private-development cases at 20/40/81
nodes. The 100k, 1m and 3m FE ladder uses actual runs, with the common
configurable soft allowance (default 3000). Larger stages run only if a
1.5x conservative measured-time projection fits the next per-pair deadline
and the study wall budget. An unexecuted stage is explicitly "not_run"; only
an actually completed 3m stage sets formal_budget_tested.

The study observes local Linux MemAvailable and Docker MemTotal, keeps at
least 2 GiB or 25% headroom, and admits at most the requested number of
128-MiB Agent-equivalent slots. A host that cannot fit the largest case
is reported blocked; no resource cap is relaxed. This is conservative
admission on a dedicated local Docker host, not a measured aggregate
container RSS guarantee. For the optional two-seed 10k probe, serial and
two-worker evaluation use independent empty checkpoint stores; resource
allocation must fit both cases at once. Record actual wall time, FE counts,
wire bytes, minimum observed host memory, accumulated oracle time and
whether matched metrics and communication counts agree. Do not compare
time-dependent audit hashes as deterministic outputs.

Only allowlisted performance aggregates are exported. The hidden mode
requires development-calibration-v1, never the official private provider
data. The private companion runs the workload with owner-only raw logs
and temporary keys. A single representative case per size is not a
complete formal test suite or ranking.
