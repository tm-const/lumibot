# Evidence and provenance

EvidenceInput extends the Phase 2 provenance approach with source/document/version,
permitted summary, type, assets, publication/availability/retrieval/observation
instants, dataset/calculation references, quality, license and explicit retention.
All timestamps are aware. Provided evidence remains untrusted and not independently
verified. A successful import is not factual validation or a data entitlement.

Historical reads reject known future publication and unavailable versions. Undated
material may use an explicit, justified availability estimate before the cutoff;
the API/UI flag the estimate and show its basis. Unknown availability stays null.
Current document research does not inherit backtest publication-date restrictions.
Future observed facts are excluded; hypothetical targets belong to a separate type.

Identity is scoped to owner and content/version metadata. Reimporting an identical
summary cannot renew retention by changing receipt time or requested TTL. Expired/
deleted identities retain a content-free tombstone. Logical purge removes source
and FTS content; access expires immediately. Browser selections and query entries
are cleared on cutoff/expiry. Hypotheses dynamically flag unavailable references
without deleting unsuccessful revisions. Forensic erasure/backups are operator policy.

Exact normalized summary groups and declared event groups help identify copies.
Counts do not prove independent confirmation; semantic news deduplication is pending.
Licensed summary export is explicit; default is local_only. Credential-bearing
URLs are rejected. No source URL is fetched by these APIs.
