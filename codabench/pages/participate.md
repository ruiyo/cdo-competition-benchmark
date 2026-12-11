# How to submit

## One upload

Upload one Python or C++ algorithm ZIP under My Submissions. The platform automatically creates 28 child Tasks, one per displayed function F1-F28. Each Task runs two fixed seeds sequentially. Do not upload one package per function and do not include selection.json.

## Package

The ZIP root must contain submission.json and the algorithm source.

Python:
- submission.json
- agent.py
- optional local modules

C++:
- submission.json
- agent.cpp
- optional local headers / source files

Use the documented cdo.submission.v1 manifest and cdo.agent.jsonl.v1 API.

## Runtime and budgets

- Maximum Task time: 10,800 seconds (3 hours).
- Internal Task budget: 10,740 seconds, including compilation.
- Packaging reserve: 60 seconds.
- 3,000,000 FEs per node, with 3,000 soft overrun.
- Consensus: total disagreement strictly below 1e-8 for 3 consecutive complete checks.

The hosted default Worker must permit the full 10,800 seconds. A lower server-side cap overrides the Phase setting.

## Distributed constraints

Each Agent may evaluate only its own local objective and communicate only with immediate neighbors through the SDK. Do not inspect other agents' state, evaluator files, task inputs or hidden Test data. Use stderr or SDK logging; stdout is reserved for the protocol.


## Function scores and overall ranking

The live leaderboard shows one Mean Fitness value under each Task F1-F28. After all 28 Tasks finish, the organizer computes Overall Average Rank by ranking submissions separately within each function and averaging the 28 fractional ranks. An incomplete submission is not included in the overall ranking.
