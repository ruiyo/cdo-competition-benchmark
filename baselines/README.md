# Baseline provenance and acceptance

All baselines must be submitted through the same public agent SDK, manifest,
runtime and evaluator as other competitors. Do not register special scoring
rules for a baseline. The V0.2 native MPI MASOIE remains a separate regression
reference, not the competition runtime.

## MASOIE SDK adapter

The submission in masoie_sdk uses C++17 and the same JSONL operations as any
other C++ entry. Run tools/prepare.py then tools/prepare_baselines.py to stage
the ordinary submission at work/submissions/masoie_sdk. The exact upstream
LLSO header is verified against its pinned Git blob; the staging copy changes
only diagnostic stdout to stderr. The original header is not redistributed
by this adapter and remains unchanged in the pinned checkout.

The optimizer retains the v0.2 population size (300), adaptive internal
learning interval, LLSO step, external learning equation, soft budget,
natural stop and population-mean representative. It uses batch oracle calls
and ordered peer exchanges instead of MPI requests. Node retirement is
handled by the public broker; no hidden control messages or free algorithm
sends are used. This is a transport compatibility variant, not a claim of
bitwise equivalence to the original asynchronous paper implementation.
Compare it with the native reference using fixed seeds and formal budgets
before using it as the official MASOIE baseline.

## CCSA-DES SDK adapter — recovered research implementation

Recovered from cdo_baselines_v3_colab.zip/cdo_baselines_v3_colab/cdo_baselines/algorithms/ccsa_des.py.
The archived source is preserved unchanged at [reference/ccsa_des_v3.py](reference/ccsa_des_v3.py).
SHA-256: b756b47a262a15baada15aafbcae6814e9268fe853aff15b0e64b8305ad64acc

The archived implementation describes itself as a reconstruction from Algorithm 1
and Eqs. (2), (5)–(9), not author-original code. The newer V10.5 archive was identified
but its raw bytes were inaccessible during recovery.

[ccsa_des_sdk](ccsa_des_sdk) is an ordinary Python/NumPy submission. The paper-like
configuration retains 34 offspring, 17 elites, 5 local steps, sigma0=1e-6,
r1=0.01, r2=0.001, beta=0.97, normalized logarithmic recombination weights,
the CSA default for cs, local ES, cumulative paths, gradient estimates, and
inner/outer step adaptation.

Contest-specific adaptations:
- Per-node seed streams replace the centralized RNG; agents have only local evaluations and neighbor weights.
- Each complete round costs 172 local FEs (5*34+2). The soft budget replaces the old hard remaining-budget check. The archived global consensus stop is not available; the adapter uses local budget stopping in both modes.
- The position and previous path are sent together; the new gradient is sent separately because it depends on the position exchange. Each delivered two-phase directed edge exchange costs (1+2)+(1+1)=5, rather than the historical logger's conceptual single 3-vector send.
- Original row-stochastic mixing weights are preserved; the self weight follows from the local neighbor-weight sum. The gradient sum includes self as in the archived code.
- Final fitness and consensus are computed only by the organizer. No special baseline SDK or scoring rule is used.

The reference-replay test runs the archived source with matched node RNG streams,
original contest cases and round-aligned budgets. This is not proof of author-original
or long-budget scientific equivalence. Check the actual workflow results.

Local trusted engineering check:
    python3 tools/rpc_competition.py --submission baselines/ccsa_des_sdk --plan test_plans/rpc_ccsa_acceptance.json --output work/ccsa-check --backend process

The archived reference is organizer-side only.

## Exact-budget engineering variants (separate identities)

Run tools/prepare.py and tools/prepare_baselines.py. The generated ordinary
submissions work/submissions/ccsa_des_exact_sdk and
work/submissions/masoie_exact_sdk have distinct algorithm IDs and use the same
SDK, isolation, accounting and scoring as participants. They are intended for
capped benchmark plans (max_fes_overrun_per_node=0).

CCSA-DES retains each complete 172-FE round. In the final remainder it performs
local ES steps, truncates the final offspring batch, renormalizes the weights
when fewer than 17 elites exist, and does not start an unfunded two-FE gradient
exchange. MASOIE retains full 300-individual initialization and complete
internal/external rounds whenever possible. Its final remainder uses local
LLSO steps, evaluates a deterministic prefix of the last trial population
and retains the already evaluated remaining rows. For budgets smaller than
300, it initializes and evaluates only the affordable initial individuals.
Neither variant pads FE counts with duplicate dummy evaluations or accesses
global information. These terminal policies are explicit engineering
adaptations, not author-original algorithms; report their separate names.
The original soft-budget variants remain available for reference replay.

Formal budgets, consensus tolerance and aggregate ranking still require
calibration. At very small budgets, the exact variants may run no
communication rounds; such tests establish interface and accounting only.
