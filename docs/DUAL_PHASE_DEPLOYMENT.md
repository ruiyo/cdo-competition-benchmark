# Dual-phase competition engineering pilot

The organizer generates one private import ZIP with two distinct tasks and phases.
The public validation plan defaults to all F1–F28, two seeds and an exact 40
FE/node smoke budget. This is not a scientifically calibrated competition
budget. A smaller or adjusted public capped plan can be supplied; total
requested runtime must fit 7200 seconds. The hidden plan comes only from the
private provider and stays outside the repository. No official ranking yet.

On the approved host, stage the two datasets, two distinct persistent
Ed25519 key pairs and two owner-controlled endpoint directories. The private
companion repository's prepare_dual_worker.py validates this setup, freezes
the public plan, verifies both bundle policies, and writes two launch scripts.
Do not reuse CI keys or development seeds.

The underlying public generator accepts:

```bash
python3 codabench/build_bundle.py --profile dual \
  --output /organizer-only/dual-v1 \
  --validation-public-key /organizer-only/validation.pub \
  --public-key /organizer-only/test.pub \
  --plan /organizer-only/data/test_plan.json \
  --nodes-json /organizer-only/data/nodes.json \
  --image APPROVED_ADAPTER_DIGEST --queue APPROVED_QUEUE_VHOST \
  --start 'YYYY-MM-DD HH:MM:SS' --validation-end 'YYYY-MM-DD HH:MM:SS' \
  --test-start 'YYYY-MM-DD HH:MM:SS' --test-end 'YYYY-MM-DD HH:MM:SS'
```

All timestamps are UTC, operator-selected and sequential. Use
--validation-plan to supply a public capped plan instead of the default.

Only the organizer imports CDO_Codabench_Dual_Phase_Pilot.zip.
Do not share the entire ZIP; its test adapter contains the private policy.
The Starting Kit alone is distributable. The code submission is still
a ZIP containing only submission.zip, with the SDK manifest and Agent source.

Task routing is fixed in trusted ingestion metadata, not participant input:

| Phase | Ingestion-only endpoint | Dataset | Score keys |
| --- | --- | --- | --- |
| Validation | /run/cdo-validation/evaluate.sock | public F1–F28 | validation_* |
| Test | /run/cdo-test/evaluate.sock | hidden provider | test_* |

Each Bridge accepts requests for only its own signed policy, runs separate
non-root agents, and uses its own persistent signing key and job store.
Neither scoring nor agents receive either Bridge mount. Require approved
task-specific mounts for ingestion where supported. If the operator cannot
guarantee task-scoped routing or approved trusted ingestion, do not deploy.
Never expose the Docker socket to participant code.

Auto-run is enabled for the dual pilot; registration remains manual.
Validation metrics are visible through the public diagnostic leaderboard;
test metrics, logs, predictions and scoring output are hidden. The final
phase allows one submission and does not auto-migrate other submissions.
The organizer must review the imported configuration, test the actual
phase/leaderboard behavior and access controls, calibrate budgets and choose
the final ranking before any public launch. A successful GitHub test is not
a live Codabench deployment.
