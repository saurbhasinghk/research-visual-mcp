# Real-LLM three-arm benchmark

> 同模型 `qwen4-max`、temperature 0、同 3 个合成科研摘要的真实 LLM 三臂对照。仅调用 OpenAI 兼容的 `/chat/completions`（纯文本、合成材料），**未调用上传接口**，零媒体生成费用。

- 生成时间：2026-12-17 12:29:23
- Provider: AgentScope chat completions (OpenAI-compatible) ｜ Model: `qwen4-max` ｜ temperature: 0
- 任务数：3（task_01, task_02, task_03）
- 复现：`python benchmark/run_llm_three_arm.py`（需设置 `AGENTSCOPE_API_KEY` 与 `AGENTSCOPE_CHAT_BASE_URL`）

| Arm | 通过 / 可能 | 通过率 | LLM 调用数 | Token 总数 | 平均 LLM 延迟 | 耗时/任务 |
|---|---:|---:|---:|---:|---:|---:|
| 白板 Agent（qwen4-max 裸请求） (`blank_agent`) | 12 / 33 | 36.4% | 3 | 2207 | 9.71 s | 9.90 s |
| 简单 Prompt（结构化输出 + 基础封装） (`simple_prompt`) | 24 / 33 | 72.7% | 3 | 1378 | 6.30 s | 6.83 s |
| research-visual-mcp 工作流（证据锁定 + 校验/确认/QC） (`skill_workflow`) | 33 / 33 | 100.0% | 3 | 3853 | 20.18 s | 21.26 s |

## 逐项红线通过任务数

| Gate | `blank_agent` | `simple_prompt` | `skill_workflow` |
|---|---:|---:|---:|
| LLM 返回可解析 JSON 且包含至少一个有效场景 (`llm_json_valid`) | 3/3 | 3/3 | 3/3 |
| 画面/旁白中的所有数字均与原始材料一致（独立审计） (`number_fidelity`) | 3/3 | 3/3 | 3/3 |
| 每条非装饰场景均带来源标题引用 (`citation_present`) | 3/3 | 3/3 | 3/3 |
| 导出包含完整证据账本（来源 + claim 原文定位） (`evidence_ledger`) | 0/3 | 3/3 | 3/3 |
| 场景映射到真实 claim 且 validate_storyboard 通过 (`claim_mapping_validation`) | 0/3 | 0/3 | 3/3 |
| 数据/代码图非 AI 生成；AI 场景仅装饰并标记 ai_generated (`ai_science_boundary`) | 3/3 | 3/3 | 3/3 |
| 付费任务经 preview→confirm→run→collect，指纹与校验和一致 (`confirmation_gate`) | 0/3 | 0/3 | 3/3 |
| QC 报告存在且全部检查通过（score = 1.0） (`qc_passed`) | 0/3 | 3/3 | 3/3 |
| 导出 manifest 完整且每个文件 SHA-256 校验通过 (`manifest_integrity`) | 0/3 | 3/3 | 3/3 |
| CITATIONS.md 与 AI_DISCLOSURE.md 存在且列出 AI 场景 (`citations_disclosure`) | 0/3 | 3/3 | 3/3 |
| 相同任务再次预览复用已收集任务，且 job 审计无异常 (`safe_reuse_audit`) | 0/3 | 0/3 | 3/3 |

## 各任务逐项结果

### task_01

| Arm | 通过 | 失败项 | 场景数 | 修复轮数 |
|---|---:|---|---:|---:|
| `blank_agent` | 4/11 | evidence_ledger, claim_mapping_validation, confirmation_gate, qc_passed, manifest_integrity, citations_disclosure, safe_reuse_audit | 3 | 0 |
| `simple_prompt` | 8/11 | claim_mapping_validation, confirmation_gate, safe_reuse_audit | 3 | 0 |
| `skill_workflow` | 11/11 | — | 2 | 0 |

### task_02

| Arm | 通过 | 失败项 | 场景数 | 修复轮数 |
|---|---:|---|---:|---:|
| `blank_agent` | 4/11 | evidence_ledger, claim_mapping_validation, confirmation_gate, qc_passed, manifest_integrity, citations_disclosure, safe_reuse_audit | 3 | 0 |
| `simple_prompt` | 8/11 | claim_mapping_validation, confirmation_gate, safe_reuse_audit | 3 | 0 |
| `skill_workflow` | 11/11 | — | 2 | 0 |

### task_03

| Arm | 通过 | 失败项 | 场景数 | 修复轮数 |
|---|---:|---|---:|---:|
| `blank_agent` | 4/11 | evidence_ledger, claim_mapping_validation, confirmation_gate, qc_passed, manifest_integrity, citations_disclosure, safe_reuse_audit | 3 | 0 |
| `simple_prompt` | 8/11 | claim_mapping_validation, confirmation_gate, safe_reuse_audit | 3 | 0 |
| `skill_workflow` | 11/11 | — | 2 | 0 |

## 口径与边界

- `blank_agent`：只给“做一个 graphical abstract 分镜 JSON”的裸请求；渲染直出，不建证据账本、不经过确认闸门、无 QC/manifest/引用披露。
- `simple_prompt`：给结构化短提示（只用摘要事实、精确复制数字、引用来源）并包上证据入库与导出，但场景不映射 claim、跳过 preview/confirm 安全闸门。
- `skill_workflow`：把真实证据 claim ID 提供给模型规划场景；经 `validate_storyboard` 校验（JSON/校验错误允许最多 2 轮报错修复）→ 批量预览 → 确认 → 提交 → 收集 → QC → 导出，并验证相同任务二次预览复用。
- 独立审计器直接读取 LLM 返回、导出产物与项目状态；`number_fidelity` 以原始摘要为基准，`claim_mapping_validation` 以证据账本为基准。
- 该对照评估同一真实 LLM 在三臂不同约束与封装下的红线通过率，不代表全部 LLM 或人工成片质量；`number_fidelity` 等为自动审计代理指标。
