# Changelog

## [0.2.0] - 2026-12-17

### Added
- `rv_preview_batch`: preview multiple media jobs without provider calls, with per-item reuse/confirmation/error status (25 MCP tools total).
- `benchmark/run_benchmark.py`: deterministic offline three-arm workflow-compliance benchmark (fixture provider, 3 tasks × 9 gates).
- `benchmark/run_llm_three_arm.py`: real-LLM three-arm benchmark via AgentScope chat completions (`qwen4-max`, temperature 0, 3 synthetic tasks × 11 gates, no upload endpoint).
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

- Initial public release: 4 workflows, evidence ledger, storyboard validation, paid-job safety gate, QC/export, 6 real AgentScope demos.
