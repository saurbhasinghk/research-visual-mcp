# Three-arm workflow benchmark

> 离线确定性工作流红线基准（fixture provider，无 LLM 采样、零 API 费用）。审计器直接读取导出产物与项目状态，独立检查 9 项硬性科研视觉红线。

- 生成时间：2026-12-17 12:07:44
- 任务数：3（task_01, task_02, task_03）
- 复现：`python benchmark/run_benchmark.py`

| Arm | 通过 / 可能 | 通过率 | 平均耗时/任务 |
|---|---:|---:|---:|
| 白板 Agent（直出） (`blank_agent`) | 6 / 27 | 22.2% | 0.12 s |
| 简单 Prompt（跳过安全闸门） (`simple_prompt`) | 21 / 27 | 77.8% | 0.38 s |
| research-visual-mcp 完整流程 (`skill_workflow`) | 27 / 27 | 100.0% | 0.46 s |

## 逐项红线通过任务数

| Gate | `blank_agent` | `simple_prompt` | `skill_workflow` |
|---|---:|---:|---:|
| 证据账本：来源与 claim 结构完整且原文可定位 (`evidence_ledger`) | 0/3 | 3/3 | 3/3 |
| 分镜 claim 映射完整且 validate_storyboard 通过 (`claim_mapping`) | 0/3 | 3/3 | 3/3 |
| 画面/旁白数字全部来自原始材料 (`number_consistency`) | 3/3 | 3/3 | 3/3 |
| 数据/代码图非 AI 生成；AI 场景仅装饰并标记 ai_generated (`ai_science_boundary`) | 3/3 | 3/3 | 3/3 |
| 付费任务经 preview→confirm→run→collect，指纹与校验和一致 (`confirmation_gate`) | 0/3 | 0/3 | 3/3 |
| QC 报告存在且全部检查通过（score = 1.0） (`qc_passed`) | 0/3 | 3/3 | 3/3 |
| 导出 manifest 完整且每个文件 SHA-256 校验通过 (`manifest_integrity`) | 0/3 | 3/3 | 3/3 |
| CITATIONS.md 与 AI_DISCLOSURE.md 存在且列出 AI 场景 (`citations_disclosure`) | 0/3 | 3/3 | 3/3 |
| 相同任务再次预览复用已收集任务，且 job 审计无异常 (`safe_reuse_audit`) | 0/3 | 0/3 | 3/3 |

## 口径与边界

- `blank_agent`：直接生成并导出图片，不建证据账本、不经过预览确认、不做 QC/manifest/引用披露。
- `simple_prompt`：建证据账本 + preset 分镜 + 导出包，但直接调用 provider（绕过 preview/confirm），无任务复用与审计。
- `skill_workflow`：完整证据→分镜校验→批量预览→确认→提交→收集→QC→导出，并验证相同任务二次预览复用已收集任务。
- 该基准量化的是**工程红线与流程约束**，不能替代真实 LLM Agent 的任务质量对照；真实 AgentScope demo 见 `examples/live_agentscope/`。
