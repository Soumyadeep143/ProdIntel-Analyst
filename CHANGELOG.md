# Changelog

## 2.0.0 — production rebuild

**Fixed**

- The model string was hard-coded to `llama-3.3-70b-versatile`, which the Groq key can no
  longer call (`404 model_not_found`), so every answer was the string
  `Error generating answer: ...`. The model is now resolved from the models the key
  actually lists, with a preference order and a `GROQ_MODEL` override.
- Startup ran `DELETE FROM documents WHERE source_type LIKE 'upload_%'`, wiping the
  knowledge base on every boot. Startup is now additive only.
- The database and vector store lived inside the application directory that a free
  instance wipes. Storage now lives under a configurable `DATA_DIR`, the app seeds a
  bundled sample corpus when the store is empty, and `/api/health` reports whether the
  storage is durable instead of implying it is.
- `/query` swallowed every exception into an answer string. LLM failures now return a
  structured error with the provider's code and the evidence that was still retrieved.

**Changed**

- ChromaDB and its ONNX embedding runtime are gone (they could not fit in a 512 MB
  instance). Retrieval is BM25 over SQLite FTS5 fused with stored term vectors.
- The API is restructured under `/api/*` with typed request models, validation errors
  that name the offending field, and a consistent `{"error": {"code", "message"}}` shape.
- Documents carry a `dataset` (`sample`, `upload`, `api`), so sample content is always
  labelled in the UI and never presented as customer data.

**Added**

- Document upload validation: extension allow-list, size cap, readable-text check,
  duplicate detection by content hash, per-file reasons on rejection.
- Ingestion jobs with real counts and timings (`/api/ingest/jobs`).
- Search history with status, latency, model and citations (`/api/history`).
- Research pipeline as a pollable job with five real stages.
- Analytics: question volume, latency average/p95, model usage, most cited documents,
  source mix.
- System view: database and FTS status, storage durability, live model resolution,
  configuration limits.
- Retrieval evaluation harness with recall@k, precision@k and MRR.
- 27 pytest tests and a dashboard rebuilt from scratch (design system, skeletons, error
  and empty states, citation previews, reduced-motion support).
