# Experiments, model artifacts and lifecycle

The existing private terminal SQLite/job/artifact owner remains authoritative.
No MLflow, second queue, vector store or model execution service is introduced.
Training requests are recorded before their bounded subprocess runs. Each model
experiment has an immutable job ID, source/configuration identity, dataset/frame,
splits, trials/rejections, selected hyperparameters, baseline metrics, calibration,
limitations, timings and a typed JSON artifact with content checksum. The
artifact checksum serves as its immutable content version.

The model list exposes experimental/queued and training states, then evaluated,
rejected, archived or explicit process failure/expiry. Administrator review
records evaluated/rejected/archived decisions. Review events append rather than
erase prior decisions; the current-state row is a projection. Review notes and
artifacts expire with their source retention. Models are not automatically
promoted. Both internal-simulation and paper approval requests return 409 until
independent strategy replay/risk qualification exists. External paper execution
and genuine forward account acceptance remain incomplete in Phase 7.

Only the server's completed owned model jobs can supply artifacts. There is no
checkpoint upload, external path, arbitrary estimator import, Python execution,
pickle or joblib loader. JSON shapes, finite values, positive scales, feature
contract and checksum are revalidated. Monitoring also requires matching model/
feature implementation identity; a source change requires requalification.

API sessions/roles/CSRF/origin controls, request size/rate limits and generic
safe errors are reused. Owned jobs and models remain private; admin access is
explicit. Writes are included in the existing audit log. Model outputs and
workspace copies inherit parent dataset expiry. Monitoring inherits the earlier
of the model and new dataset expiries. Supplied factor/allocation/stress inputs
require explicit retention. Protected result exports and UI duplication are
disabled. Local operator backups/physical erasure remain an operational policy.

Final-test reservations are atomic and durable across cancellation/failure,
idempotent retries and dataset revisions. The overlap key includes owner, symbol
and interval, shared by strategy and model research. Acknowledged repeats are
marked previously exposed. Historical monitoring cannot consume a model's
untouched test interval. This application ledger is not a claim that an external
researcher has never seen the market history through another tool.

## Monitoring and prerequisite boundary

Retrospective diagnostics compare available feature means with saved training
means/scales and track missing fractions, prediction samples, training age and
configured alerts. Timestamps and feature availability accompany predictions.
Pipeline missingness, feature shifts and staleness are distinct alerts; they do
not prove concept drift or performance degradation. No automatic retraining,
replacement or approval occurs. Error/calibration monitoring against newly
arriving outcome labels and genuine timestamped forward deployment are pending.

Phase 8 still has inactive specialist contracts and offline evidence/hypothesis/
budget infrastructure, without qualified prompts/model supervision. Therefore
AI-launched experiments and autonomous interpretations remain unavailable.
No prompt/runtime/skill was changed and no paid inference fallback was used.
The existing Login with ChatGPT qualification gate still applies to later work.

Five focused API/worker tests passed: actual spawned feature/model jobs, source
retention/export denial, idempotent overlapping holdouts, artifact integrity,
review/promotion denial, monitoring cutoffs, ownership/viewer denial, resource
limits and real-quote options comparison with missing-liquidity rejection.
These tests do not qualify external paper execution or AI behavior.
