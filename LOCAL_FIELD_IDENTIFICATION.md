# Local template field identification

## Workflow

Case preparation defaults to deterministic local detection and does not call an external AI service. Users can explicitly choose AI Detection when organization authorization permits it; the AI result remains a suggestion and gets the same manual confirmation. System templates and custom versions with valid completed analysis keep the existing fast path. Valid declared placeholders can be reused. Otherwise preparation returns suggestions and unresolved blanks without modifying content or marking analysis complete.

The case wizard and supporting document creator display the shared field review panel. Users can edit labels, keys, types, required status, and insertion paragraph; remove suggestions; add fields; or explicitly confirm that no fillable fields are needed. Confirmation is bound to the template version and SHA-256 source digest. The backend rechecks visibility, permissions, source content, field schema, and insertion locations before persisting. The insertion compiler preserves source text and escapes text nodes; it does not accept replacement HTML.

## API

- `POST /api/clients/{client_id}/cases/template-prepare` returns status and local findings. A review response contains `source_hash`, `findings`, `unresolved`, and `source_nodes`.
- `POST /api/clients/{client_id}/cases/template-confirm` accepts `{ "case_data": <case request>, "confirmation": <field confirmation> }`.
- `POST /api/cases/{case_id}/supporting-documents/prepare` and `/confirm` provide the same workflow for supporting templates.

The confirmation object contains `template_id`, `version_id`, `source_hash`, `field_schema`, `insertions` (`node`, Unicode code-point `offset`, and field `key`), and `confirm_no_fields`. An empty schema is rejected unless `confirm_no_fields` is explicitly true. A stale hash returns HTTP 409; invalid mappings or locations return HTTP 422. Existing completed analysis is immutable through this flow.

## Catalog coverage

See [LOCAL_FIELD_DETECTION_COVERAGE.md](LOCAL_FIELD_DETECTION_COVERAGE.md). The current source catalog has 16 categories, 51 case types, and 298 system templates (51 primary, 247 supporting). The registry has 86 canonical keys, including 66 keys generated from system template schemas, and 24 shared multilingual base definitions. The generated case-type index tracks each schema key. English schema labels supplement the Hindi and Marathi aliases. The coverage report distinguishes catalog workflow coverage from per-pattern detection accuracy. Unknown and ambiguous content remains a manual configuration task.

## Compatibility and operations

No migration or environment variable is required. Google Drive, encrypted database fallback, backup, and 15-day temporary content retention flows remain in the existing storage layer. Optional AI Detection is available in the review panel only when the existing organization preference permits external processing. A selected AI request uses a single model attempt; failures return local suggestions with a generic error so users can continue manually. Formatting behavior is unchanged.

## Performance measurement

On the local development environment, the detector processed a synthetic 484-character, 29-text-node template 500 times in 399.93 ms total (0.800 ms average per detection). Importing the detector and its dependencies took 490.64 ms in a separate fresh-process measurement. This is a local computation microbenchmark; HTTP, authorization, database, Google Drive, and browser latency were not included.

Rollback by deploying the previous backend and frontend revisions together. The added confirmation API and review UI have no persistent schema dependency.
