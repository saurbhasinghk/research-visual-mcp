# Changelog

## [0.5.1] - 2026-12-18

### Fixed
- `rv_doctor` now recognizes generic and compatible-alias gateway keys, and reports optional media/chat base URL configuration.
- README clarifies that `gateway` requires the current adapter contract; `.env.example` documents placeholder replacement.

### Tests
- 37 tests passing locally and in GitHub Actions CI.

## [0.5.0] - 2026-12-17

### Added
- Generic `gateway` provider alias and `GATEWAY_API_KEY` / `GATEWAY_MEDIA_BASE_URL` / `GATEWAY_CHAT_BASE_URL` / `GATEWAY_LLM_MODEL` environment variables; legacy provider/env names remain accepted for backward compatibility.
- Public README/CHANGELOG/config examples now use vendor-neutral “兼容网关” wording; live demo directory renamed to `examples/live_gateway/`.

### Tests
- 36 tests passing locally and in GitHub Actions CI.

## [0.4.1] - 2026-12-17

### Added
- Capture 兼容网关 `usage` metadata from image handles and video task polling into `job.metadata.provider_usage`.
- Explicit `Job.actual_cost_usd: null` field and `rv_list_jobs` output to distinguish unavailable actual billing from estimates.

### Investigated / blocked
- Verified 兼容网关 chat completions return token usage only; video task status returns duration/resolution/count usage only; no cost/billing/price fields in responses or headers. `/models` has no pricing, `/openapi.json` and `/docs` return 404, and local gateway docs provide no billing endpoint.
- Therefore actual monetary cost recording (`actual_cost_usd`) remains unimplemented; `spent_usd` stays estimated. Reproduction steps and blocker are documented in README “成本与 usage 边界”.

### Tests
- 35 tests passing locally and in GitHub Actions CI.

## [0.4.0] - 2026-12-17

### Fixed
- `submit_job` now enforces `min(project.budget_usd, RV_MAX_PROJECT_USD)` as well as the project budget.
- `cancel_job` only marks `CANCELLED` after provider confirmation; failed/unsupported cancellation keeps the task visible and is reported by `rv_job_audit`.
- `rv_collect_ready_jobs` isolates per-job collection failures instead of aborting the batch.
- Empty `RV_ROOT` now falls back to `~/.research-visual-mcp` instead of the current working directory.
- Video freeze QC is context-aware: static/title/diagram scenes may freeze; dynamic `AI_BROLL` clips fail on unexpected freeze.

### Added
- `cost_basis=estimated` metadata/audit field to distinguish estimated spend from actual provider billing.

### Tests
- 32 tests passing locally and in GitHub Actions CI.

## [0.3.2] - 2026-12-17

### Added
- Paid-provider cost guard: preview warns (`metadata.warnings`) when a non-local provider has `estimated_cost_usd=0`; `RV_REQUIRE_COST_ESTIMATE=1` rejects zero-cost paid previews. Budget limits are now checked after adapter cost estimation.
- README three-arm comparison reframed as a compact table with explicit scope/limitations; HTTPS reverse-proxy note for remote HTTP.

### Tests
- Added paid-provider zero-cost warning/requirement test (27 tests total).

## [0.3.1] - 2026-12-17

### Added
- Enforced `RV_HTTP_TOKEN` bearer authentication for Streamable HTTP (`Authorization: Bearer <token>`); non-loopback binds now refuse to start without a token.
- Automated HTTP auth tests (401 without/wrong token, authenticated MCP handshake, non-loopback guard); tests increased to 26.

## [0.3.0] - 2026-12-17

### Added
- `paper_ready` source type for `rv_ingest_sources`: import a `paper-ready` `results.json` directly into the evidence ledger (bilingual results text as claims, caveats, and the exported PNG figure copied into project sources).
- One-command bridge demo `examples/paper_ready_bridge/run_bridge_demo.py` (paper-ready results.json -> evidence -> graphical abstract export).
- Automated Streamable HTTP smoke test in CI (`tests/test_mcp_http_smoke.py`).
- README preview contact sheet (`docs/preview.png`), feedback issue template and CI Python 3.11/3.12 matrix.
- Real-LLM three-arm benchmark script and recorded results (`benchmark/run_llm_three_arm.py`, `benchmark/results/llm_three_arm/`).

### Tests
- 24 tests passing locally and in GitHub Actions CI.

## [0.2.0] - 2026-12-17

### Added
- `rv_preview_batch`: preview multiple media jobs without provider calls, with per-item reuse/confirmation/error status (25 MCP tools total).
- `benchmark/run_benchmark.py`: deterministic offline three-arm workflow-compliance benchmark (fixture provider, 3 tasks × 9 gates).
- `benchmark/run_llm_three_arm.py`: real-LLM three-arm benchmark via 兼容网关 chat completions (`qwen4-max`, temperature 0, 3 synthetic tasks × 11 gates, no upload endpoint).
- Automated MCP Streamable HTTP smoke test (`tests/test_mcp_http_smoke.py`).
- README preview contact sheet (`docs/preview.png`) and feedback issue template.
- Export converts provider raster assets (PNG) to valid PDF when PDF output is requested.

### Fixed
- Evidence sentence splitting no longer breaks decimal numbers such as `p = 0.003`.
- Preset display text clips on sentence/word boundaries instead of cutting mid-number.
- README test/tool counts and regression-support docs synced with actual behavior.

### Benchmarks
- Offline deterministic compliance: blank 22.2% / simple prompt 77.8% / full workflow 100%.
- Real-LLM (`qwen4-max`): blank 36.4% / simple prompt 72.7% / full workflow 100%.

### Tests
- 22 tests passing locally and in GitHub Actions CI.

## [0.1.0] - 2026-12-16

- Initial public release: 4 workflows, evidence ledger, storyboard validation, paid-job safety gate, QC/export, 6 real 兼容网关 demos.
