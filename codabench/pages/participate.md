# How to submit (private pilot)

Use Python 3.12/NumPy or C++17/Eigen through the CDO SDK. The submission directory contains submission.json and source files according to the technical guide. The SDK and all counters are managed by the organizer.

The upload is a ZIP containing **only** a file named submission.zip. The inner ZIP contains submission.json at its root, with agent.py or C++ sources and permitted local files. Do not include a participant metadata.yaml command in the outer ZIP. The inner ZIP must contain no symlinks, special files, absolute paths, traversal paths, duplicate or case-colliding entries. Both compressed and expanded size are limited to 32 MiB, with at most 2048 entries.

Use the included example ZIPs for the first test. Sign in to the approved private Codabench competition, register, wait for organizer approval, and upload the outer ZIP from My Submissions. The organizer manually approves execution in this pilot. The Results page is for diagnostic verification only; the pilot leaderboard is hidden.

The platform ingestion container forwards the inner ZIP to the organizer-authorized isolated evaluator. The evaluator owns the data, runs separate node containers and returns signed metrics. The scoring container validates that receipt. Failed isolation, invalid packages or timeouts yield no valid score. No fallback to unrestricted host execution is permitted.

The hosted-worker deployment is pending approval; importing a bundle alone does not enable isolated evaluation. This kit does not contain private test data or the evaluator signing key.
