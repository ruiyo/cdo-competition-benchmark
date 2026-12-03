# Distributed Consensus Black-Box Optimization

**Private engineering pilot — V0.7.** Not an official competition launch.

A network of agents uses local black-box evaluations and neighbor messages to optimize a common decision. Submit an algorithm, not a solution vector. Both Python and C++ use the same SDK, oracle, communication accounting and independent scorer.

This pilot uses F1, 20 nodes, 100 dimensions, seed 2026, and a soft 38-FE threshold per node. Its hidden diagnostics display fitness, disagreement, mean communication cost and total FEs. The pilot does not define final ranking, formal budgets, or hidden instances.

The organizer must configure an approved evaluation bridge and runtime before accepting any submissions. The standard hosted queue is not yet verified. No participant code is executed in the platform ingestion/scoring containers.
