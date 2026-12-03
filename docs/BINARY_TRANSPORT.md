# CDO1 binary transport and staged budget validation (V0.6.1 preview)

## Participant contract

The existing submission schema and API identifier cdo.agent.jsonl.v1 identify
the stable logical SDK contract. They do not require that every numeric array
use JSON text. Both SDKs expose the same methods and return types. The organizer
selects a fixed codec per run using --transport jsonl (compatibility default)
or --transport binary. The environment variable CDO_TRANSPORT communicates the
choice to the SDK. No in-band codec switching or custom protocol is accepted.

Python uses NumPy for float64 packing; C++17 uses explicit IEEE754 binary64
encoding. The binary format preserves finite float64 values including signed
zero. Control metadata and scalar messages continue to use JSON.

## Frame format

Every binary request/response uses exactly:

| Bytes | Meaning |
| --- | --- |
| 4 | ASCII CDO1 |
| 4 | Unsigned little-endian JSON metadata byte count |
| 4 | Unsigned little-endian payload byte count |
| metadata length | UTF-8 JSON object |
| payload length | contiguous little-endian IEEE754 float64, C row-major order |

Maximum entire frame is 2 MiB including header, and metadata is at most
65536 bytes. All lengths are checked before allocation/read. No compression,
pickle or arbitrary object decoding is used. An absent array requires zero
payload bytes. An array-bearing frame has exactly one _f64 descriptor with
field and shape. The corresponding ordinary numeric field must be absent
from metadata. Shapes are one or two positive dimensions; payload length
must equal 8 times the shape product. A two-dimensional batch has at most
2048 rows and must match the problem dimension on the server.

| Operation / result | _f64.field | shape |
| --- | --- | --- |
| evaluate request | points | [batch, dimension] |
| send_vectors request | vectors | [population, dimension] |
| finish request | x | [dimension] |
| evaluate success | values | [batch] |
| receive vector message | message.vectors | [population, dimension] |

Other operations have zero payload. Request id and op, success/error
metadata, neighbor tags, scalar values and all counters follow the existing
logical protocol. No sender identity or population_count is accepted from
the participant. Frame parsing does not confer permission to evaluate
another agent, communicate with a non-neighbor or access a global objective.
The same trusted Session validates all operations. Reject malformed/truncated
frames, duplicate JSON keys, unknown array fields, non-finite values and
dimension mismatches. A protocol violation invalidates the run.

## Resource and scoring rules

Mailbox resource accounting is normalized to 128 bytes per message plus
8 bytes per scalar or vector coordinate. Both transports store validated
float64 populations in the same broker; the 4 MiB receiver and 32 MiB
aggregate logical mailbox limits and 256-message receiver limit remain.
This replaces the prior JSON-serialized mailbox byte metric and is not an
actual process-memory measurement. The 2 MiB per-wire frame limit is still
independent of logical accounting. JSONL can fit fewer high-precision
coordinates than binary in a frame. The organizer must use one fixed
transport and resource policy for formal comparisons.

FE counts, the complete-last-iteration rule, communication score
(send events + vector count), objective and consensus scorer are unchanged.
Transport request/response bytes, codec times and wall time are diagnostic
measurements only. This is not a public sandbox certification.

## Acceptance plan

Compare the same submission, case, seed and FE plan under JSONL and CDO1.
Verify exact final solution SHA256, fitness, disagreement, per-node FE,
FE overshoot, event counts and transmitted vector counts. The synchronous
fixtures are intentionally deterministic; general asynchronous agents
are not guaranteed deterministic across executions.

| Workload | Matched pairs | Backend |
| --- | ---: | --- |
| NumPy conformance | 10 | trusted process |
| C++ conformance | 10 | trusted process |
| CCSA-DES 20/40/81-node scale | 3 | Docker |
| CCSA-DES 20-node 8600-FE | 1 | Docker |
| MASOIE complete population exchange | 1 | Docker |

The comparison reports bytes, end-to-end wall time, codec processing times
and observed speedup. The reduction gate applies to nontrivial baseline
workloads, not tiny control-only messages. There is no assumed speedup.
Three negative Docker tests cover oversized binary headers and forbidden
neighbor access in Python and C++. The previous JSONL and native MPI
regression workflows also run on the updated source.

## Budget progression and compute guard

After the paired acceptance passes, the workflow runs F1, 20 nodes, seed
2026 with CCSA-DES's recovered research reconstruction under the binary
codec. Every round costs 172 FEs per node. For a requested threshold B,
verify each node's actual count equals ceil(B/172)*172.

| FE threshold/node | Run timeout | Gate |
| ---: | ---: | --- |
| 100,000 | 30 min | paired conformance passed |
| 1,000,000 | 40 min | 100k passed; 1.5 times extrapolated runtime <= 30 min |
| 3,000,000 | 90 min | 1m passed; 1.5 times extrapolated runtime <= 60 min |

Each stage uses its own GitHub-hosted job and archives actual logs, profiles,
and gate report. Pushes may advance automatically only if the preceding
stage passes the conservative measured-throughput gate. A manual dispatch
can lower the maximum requested budget. A skipped job is not a successful
full-budget experiment. The 1.5 multiplier and gate limits are engineering
resource decisions, not performance guarantees or formal contest settings.
Do not extrapolate this single-case/single-algorithm study to all 28 problems,
MASOIE, 81-node runs or Codabench infrastructure.

## Reproduce

    docker build -f docker/agent-python.Dockerfile -t cdo-agent-python:0.6.2 .
    docker build -f docker/agent-cpp.Dockerfile -t cdo-agent-cpp:0.6.2 .
    python3 tests/binary_protocol_test.py
    python3 tools/prepare.py
    python3 tools/audit.py
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_long.json --output work/jsonl-demo --transport jsonl
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_scale_long.json --output work/binary-demo --transport binary
    python3 tools/compare_transports.py --jsonl work/jsonl-demo --binary work/binary-demo --output work/codec-comparison.json --require-smaller

Use distinct empty output folders. See the actual workflow artifacts for
measured results, not the development plan.

## V0.6.2 follow-up

V0.6.1's 25 matched pairs and 100,000-FE threshold passed. The 1m and 3m jobs were skipped by the gate. V0.6.2 keeps the CDO1 codec and adds a separate optional Unix channel. The gate thresholds are unchanged; the new 100k paired channel test and later budget stages use the updated runtime images. See [DIRECT_CHANNEL.md](DIRECT_CHANNEL.md) for measured history and new acceptance tests.
