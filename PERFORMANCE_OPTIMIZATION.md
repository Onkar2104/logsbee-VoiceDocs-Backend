# Performance optimization notes

This branch contains the first performance changes for template version history, shared Drive operations and document opening. No database migration or production infrastructure change is required.

## Timing instrumentation

Set `PERFORMANCE_TIMING_ENABLED=true` on the backend to emit one aggregate `Server-Timing` header. The header records application time, SQL execution and query count, authorization and identity calls, Drive connection/token/folder/search/HTTP work, content upload/download, checksum/encoding/decoding/resolution/hydration/staging/backup, DOCX parsing/generation, Gemini processing/retry delay, and document serialization. `PERFORMANCE_TIMING_ENABLED=false` (the default in the example files) disables response timing.

Values contain elapsed milliseconds and operation counts only. The instrumentation does not log content, credentials, tokens or user identifiers. Nested measurements overlap: for example, `drive_download` is included in `content_resolve`, and `drive_token_refresh` is included in `drive_token`; do not add nested durations together.

## Template version-list API

`GET /api/templates/{template_id}/versions` now returns version metadata and the existing 10-record pagination. It no longer returns content fields. Language, schema, review/activation metadata, storage/retention status, reviewer ID, timestamps and latest usable version data remain available. Clients load selected content through `GET /api/templates/{template_id}/versions/{version_id}`. This is an intentional response-contract change for the list endpoint; update external clients that previously relied on content embedded in list items.

## Request-local reuse

The backend shares verified template content, Google Drive connection rows and freshly issued access tokens within a single request. The cache is isolated by request and keyed with organization/owner/resource/version/storage references and checksums where applicable. It is bounded to eight entries and 2 MiB. It is discarded when the request ends, including when response timing is disabled. Authorization remains in the existing route/service path, and Drive content is checksum-verified before caching. Writes change the cache identity through storage metadata; no browser or persistent content cache is added. Drive HTTP uses a shared connection pool with per-call authorization headers; the pool closes at application shutdown.

## Rollout and rollback

Deploy the backend and frontend feature branches together so the editor requests content through the selected-version endpoint. Keep `PERFORMANCE_TIMING_ENABLED=false` unless collecting timings. No migrations, new workers or paid services are required. Use the current feature branch deployment process and keep both repositories on their performance branches; do not merge to `main` as part of this change.

To roll back, redeploy the prior backend and frontend revisions together. The API change is application-only and does not alter stored content, so rollback requires no data restoration or migration. The commits for this increment are `728a492` (backend history API) and `b2deada` (frontend selected-version loading); subsequent phase commits are listed in the implementation report.

## Benchmarking

Collect a warm-service baseline and post-change timings with the same account, template and network path. Request a page of 10 custom template versions and inspect the single `Server-Timing` header: the metadata list should report zero `drive_download` calls. Then request one version detail and verify that only the selected version is loaded. For preview/prepare routes, compare `content_resolve_calls` with `drive_download_calls` and check that repeated resolution within one request does not trigger another download. Do not compare overlapping nested timings as additive values.

For document UI checks, open an original document and confirm the editor becomes usable before version history finishes; open the Versions panel to fetch deleted history; switch to the formatted tab to load formatted content; switch documents quickly and confirm old responses do not replace the current document. Also test opening a template, changing versions, and saving a draft.

Production database location, region, plan and connection-pool settings are unchanged. Continue using an internal database URL and colocating backend/database resources when deployment configuration already supports it; do not migrate databases or purchase infrastructure as part of this change.
