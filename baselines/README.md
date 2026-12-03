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

## CCSA-DES

Chen et al., IEEE TEVC 29(6), 2819–2833 (2025),
DOI 10.1109/TEVC.2025.3525713. The paper and prior experiment notebook
reference have been identified, but no author-verified full implementation
has been recovered for this repository. Do not label an approximate
reimplementation as the official algorithm. Once the full source and
provenance are available, port it using the same SDK submission contract,
compare local update equations and stopping/communication behavior, and
validate fixed-seed metrics against the reference. Until then its official
baseline integration is pending. The general SDK does not depend on it.
