# Distributed Consensus Black-Box Optimization

**28-function competition · one upload · Python / C++**

The CDO competition evaluates distributed black-box optimization algorithms using local objective evaluations and neighbor-only communication.

## At a glance

| Setting | Validation | Test |
|---|---|---|
| Dataset | Public CDO-2025 F1-F28 | Sealed private 28-instance suite |
| Tasks per submission | 28 | 28 |
| Seeds per function | 2 | 2 |
| Task time limit | 3 hours | 3 hours |
| FE budget | 3,000,000 per node | 3,000,000 per node |
| Consensus threshold | Total disagreement < 1e-8 | Total disagreement < 1e-8 |
| Stable checks | 3 consecutive rounds | 3 consecutive rounds |
| Live leaderboard | One Mean Fitness column per Task | One Mean Fitness column per Task |
| Overall ranking | Organizer-side average of 28 per-function fractional ranks | Organizer-side average of 28 per-function fractional ranks |

## How it works

Upload one algorithm ZIP. Codabench creates 28 child Tasks, one per function. Each Task runs two fixed seeds and returns their mean Fitness. The live Codabench table shows one Mean Fitness cell for each F1-F28 Task. After all 28 Tasks finish, the organizer joins the scores under the root submission and computes Overall Average Rank from the 28 per-function fractional ranks.

Lower Overall Average Rank is better. Raw Fitness values are not compared across different functions. Codabench native avg_rank is not used for this multi-task layout.

Validation exposes the public benchmark. Test keeps hidden instance identifiers, parameters, topologies, seeds and detailed outputs private. Public competition listing does not make the hidden dataset public.
