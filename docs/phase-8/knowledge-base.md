# Knowledge foundation

Reuse private terminal SQLite and SQLite FTS5 for owned permitted summaries; no
vector database or embedding provider is added. Search uses literal quoted terms,
parameterized SQL, ownership, retention and temporal checks. Results are paged and
explicitly limited to a 2,000-record scan; no complete-universe claim is made.

GET/POST /api/v1/evidence, GET/DELETE /api/v1/evidence/{id}, and its licensed
/export endpoint implement source curation. GET/POST /api/v1/hypotheses preserve
proposed/contradicted/inconclusive revisions and optional revision_of links.
References must be accessible at the declared cutoff. Self-declared validated
status is rejected. Returned source_status is availability, never validation.

Existing strategy/research definitions remain at their original owners. Automated
PDF ingestion, authorized provider retrieval, semantic deduplication, embeddings,
report-to-evidence hydration and a complete research-run memory service are pending.
