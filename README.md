# research-visual-mcp

> **一句话**：把论文、摘要和实验材料变成可审核的科研视觉内容——论文解释视频、graphical abstract / 期刊封面、会议报告视觉、招新 / 科普短视频。
>
> 作者：牛旭东 ｜ 版本：0.4.1 ｜ 领域：AI4S 科研视觉 / MCP 工作流 ｜ 作品链接：`https://github.com/saurbhasinghk/research-visual-mcp`

**结论先行**：普通生图 / 生视频工具能“画得像”，但很难保证“科研不出错、可追溯、可复现”。research-visual-mcp 用 **25 个 MCP 工具**把流程锁成：证据账本 → 分镜校验 → 代码图 / 装饰 B-roll → 付费确认 → QC → 带引用、校验和与 AI 披露的导出。已完成 **4 类科研视觉工作流**、**35 项自动化测试**、MCP stdio / HTTP 冒烟、离线三组红线基准与**真实 LLM 三臂对照**，以及 **6 个真实 AgentScope demo**（qwen-image-3.0 × 3 + wan3.0-video-prime × 3，6/6 QC 通过，全程不调用上传接口）。

![真实 AgentScope demo 预览：qwen-image-3.0 × 3 + wan3.0-video-prime × 3，未调用上传接口](docs/preview.png)

## 一、业务价值：解决什么问题？

论文组会、开题、会议报告和论文宣传中，科研人员常要反复做讲解视频、graphical abstract、标题页和科普短视频；普通 AI 工具容易编造数据图、漏引用、把示意图伪装成实验结果，生成任务还可能重复扣费。适合：需要做论文汇报、会议视觉、科研短视频的研究生、课题组与科研传播人员。

## 二、解决方案：核心思路

不是提示词集合，而是本地 **MCP Server**：

| 工作流 | 规格 | 产出 |
|---|---|---|
| `paper_explainer` | 60–180s，16:9 | 论文讲解视频、字幕、引用、真实图表、代码示意图、装饰 B-roll |
| `graphical_abstract` | 16:9 / 4:3 / 1:1 | graphical abstract、期刊封面、会议海报；PNG/PDF |
| `talk_visuals` | 16:9 | 标题页、章节页、图表页、转场、结束页 |
| `social_science` | 30–60s，9:16 | 招新 / 科普短视频、钩子、短句字幕、平台安全区 |

1. **证据先于画面**：`rv_ingest_sources` 建证据账本，旁白、屏幕文字、数字和单位必须映射到 `CLAIM-*` 与来源；
2. **科研红线内嵌**：真实数据图、显微镜 / 凝胶 / 分子结构禁止 AI 重绘，数据图用代码确定性渲染，AI 只做装饰 B-roll 并强制披露；
3. **付费安全闸门**：`rv_preview_job → rv_confirm_job → rv_run_job → rv_job_collect`，任务指纹 + 一次性确认，中断可恢复不重投；
4. **可审核导出**：图像 / 视频 QC、引用清单、文件校验和、AI disclosure 一起打包。

## 三、实际效果

- **真实产物**：6 个 AgentScope demo（3 图 + 3 段 5s / 480P 视频，其中 1 段用 qwen-image 返回 URL 作参考图的 I2V，无上传），全部 QC 通过；另有 4 个合成示例覆盖四类工作流，见 `examples/live_agentscope/`。
- **工程验证**：35 项测试通过；MCP stdio 与 Streamable HTTP 均纳入自动化测试（工具列表、doctor 与调用链）。
- **三组增益对照（自动审计代理指标，不等同于人工成片质量评估）**：

| 对照臂 | 离线红线（3 任务 × 9 项，fixture） | 真实 LLM 红线（qwen4-max，3 摘要 × 11 项） | 备注 |
|---|---:|---:|---|
| 白板直出 / 裸请求 | 6/27（22.2%） | 12/33（36.4%） | 无证据账本 / 确认闸门 / QC |
| 简单 Prompt | 21/27（77.8%） | 24/33（72.7%） | 跳过 claim 映射与安全闸门 |
| research-visual-mcp 完整流程 | 27/27（100%） | 33/33（100%） | 证据锁定→校验→确认→QC→导出 |

  真实 LLM 仅调用 `/chat/completions` 纯文本接口（合成摘要，**未用上传接口**），temperature 0，3/3 首轮通过；复现 `python benchmark/run_llm_three_arm.py`，明细 `benchmark/results/llm_three_arm/SUMMARY.md`；离线基准复现 `python benchmark/run_benchmark.py`，明细 `benchmark/results/SUMMARY.md`。局限：单模型、小样本、自动审计，未含人工成片质量评估。
- **安全与容错**：提交阶段同时受项目预算与 `RV_MAX_PROJECT_USD` 限制；供应商取消失败/不支持时保留运行态并纳入 audit；批量收集单项失败不中断；`spent_usd` 明确为预估（`cost_basis=estimated`）。
- **QC 策略**：标题/文字/代码图允许静态帧；`AI_BROLL` 动态视频出现冻结会判失败。
- **已知问题**：当前网关 `wan3.0-video` 返回 `ASP.BIZ.MODEL_PRICE_NOT_FOUND`，真实 demo 使用 `wan3.0-video-prime`。

## 四、引用与致敬

- **原创**：MCP 工具面、证据账本与数字校验、付费确认 / 恢复状态机、四类工作流 preset、QC 与导出 manifest、真实 demo 脚本。
- **借鉴**：`manhuaju-skills-pack` / `short-drama-produce`（MIT）的 prepare→confirm→run→collect→audit 与任务指纹思想；`media-api-hub` 的 AgentScope / ShyfAI 端点契约；`wan3-prompt-expert` 的提示词契约校验思想；`asset-qc-audit` 与 `ai-drama-studio-wan3` 的 QC 思路；Bohrium CLI；`paper-ready` 的确定性渲染与数字溯源理念；Okabe-Ito 色盲友好配色。未复制第三方代码，详见 `THIRD_PARTY_NOTICES.md`。

**欢迎试用反馈**：欢迎在 GitHub / Gitee 评论区留下真实使用反馈（优缺点均可）并附**玻尔学术码**：`8aifbchk`。有效反馈赠 10,000 光子，高质量反馈赠 30,000 光子。

---

## MCP 工具

### 项目与证据
- `rv_init_project` / `rv_list_projects` / `rv_get_project`
- `rv_create_demo`：一键生成四类工作流之一的本地合成 demo 项目
- `rv_ingest_sources`：支持 `file`、`text`、`doi`、`url`、`bohr_pdf`、`paper_ready`（直接导入 paper-ready 的 `results.json` 与图表作为证据）
- `rv_build_evidence` / `rv_update_claim` / `rv_list_jobs`
- `rv_doctor`：检查 Python、ffmpeg、RV_ROOT、可选 API Key 与 Bohrium CLI

### 分镜与渲染
- `rv_create_storyboard` / `rv_update_scene` / `rv_validate_storyboard`
- `rv_render_scene`：单镜预览 PNG/MP4（不必等整片导出）
- `rv_render_diagram`：`bar` / `line` / `scatter` / `flowchart` / `text_card`

### 付费生产安全闸门
- `rv_preview_job`：只预览；相同指纹且产物完整的已收集任务自动复用（`reuse_existing=false` 可强制重做）
- `rv_preview_batch`：一次预览多个任务，逐项返回确认码/复用状态/错误，不调用任何供应商
- `rv_confirm_job`：一次性确认码绑定任务指纹
- `rv_run_job`：提交已确认任务
- `rv_job_status` / `rv_wait_job` / `rv_job_collect` / `rv_collect_ready_jobs` / `rv_job_cancel` / `rv_job_audit`

### QC 与导出
- `rv_qc_project`：证据、图像、视频、音频检查
- `rv_export_project`：视频 / 视觉、字幕、引用、QC、manifest、AI 披露

## 安装

要求：Python 3.11+、`uv`、`ffmpeg` / `ffprobe`。PDF 本地解析建议安装 `PyMuPDF`。

```bash
git clone https://github.com/saurbhasinghk/research-visual-mcp.git
cd research-visual-mcp
uv venv --python 3.11
uv pip install -e ".[pdf,tts,dev]"
```

复制环境变量模板：

```bash
cp .env.example .env
```

只填写你实际要使用的供应商 Key；不要把 `.env` 提交到 Git。

## 启动 MCP

### stdio（ZCode / Claude Desktop 默认）

```bash
python -m research_visual_mcp --transport stdio
```

ZCode 工作区配置示例（`configs/zcode.mcp.json` 是模板，使用前替换为本机绝对路径）：

```json
{
  "mcp": {
    "servers": {
      "research-visual-mcp": {
        "type": "stdio",
        "command": "/absolute/path/to/research-visual-mcp/.venv/Scripts/python.exe",
        "args": ["-m", "research_visual_mcp"],
        "cwd": "/absolute/path/to/research-visual-mcp",
        "env": {"RV_ROOT": "/absolute/path/to/rv-data"},
        "timeoutMs": 120000
      }
    }
  }
}
```

重启 ZCode 会话后，在「设置 → MCP」确认服务已连接。本仓库已创建本地 `.zcode/config.json`（被 `.gitignore` 忽略），重启后应出现 `mcp__research-visual-mcp__*` 工具。

### Streamable HTTP（本地工作台）

```bash
python -m research_visual_mcp --transport streamable-http --host 127.0.0.1 --port 8765
# 设置 RV_HTTP_TOKEN 后，所有 HTTP 请求必须携带 Authorization: Bearer <token>
RV_HTTP_TOKEN=change-me python -m research_visual_mcp --transport streamable-http --host 127.0.0.1 --port 8765
```

端点：`http://127.0.0.1:8765/mcp`。默认只监听 localhost；绑定非 loopback 地址时必须设置 `RV_HTTP_TOKEN`（否则拒绝启动），建议仍配合认证反向代理。

## 一次典型调用

```text
rv_init_project(name="My paper explainer", workflow="paper_explainer", duration=90, aspect_ratio="16:9")
rv_ingest_sources(project_id, sources=[{"type":"file","path":"/abs/paper.pdf","license":"CC-BY"}])
rv_build_evidence(project_id)
rv_create_storyboard(project_id, instruction="面向研究生，解释问题、方法和结论", max_claims=6)
rv_validate_storyboard(project_id)
rv_preview_job(project_id, modality="image", provider="agentscope",
               payload={"prompt":"Decorative conceptual science background only; no data chart, no text","size":"1920*1080"},
               outputs=["assets/broll.png"], estimated_cost_usd=0.0)
rv_confirm_job(project_id, job_id, "CONFIRM <job_id> <code>")
rv_run_job(project_id, job_id)
rv_job_status(project_id, job_id)
rv_job_collect(project_id, job_id)
rv_qc_project(project_id)
rv_export_project(project_id)
```

## 供应商

| 能力 | 默认 | 环境变量 |
|---|---|---|
| 图片 | AgentScope `qwen-image-3.0` | `AGENTSCOPE_API_KEY`、`AGENTSCOPE_MEDIA_BASE_URL` |
| 高保真图片编辑 | ShyfAI `gpt-image-2.6` | `SHYFAI_API_KEY`、`SHYFAI_BASE_URL` |
| 视频 | AgentScope `happywan` / `wan3.0-video` | 同 AgentScope |
| 配音 | Edge TTS（可选） | 无需 Key；需安装 `research-visual-mcp[tts]` |
| 文献 / PDF | Bohrium CLI 2.12.0（可选） | `BOHR_BIN`；付费命令必须显式 `allow_paid=true` |

所有付费任务都受 `RV_MAX_JOB_USD` 与项目 `budget_usd` 限制；付费 provider 若 `estimated_cost_usd=0` 会写入 `metadata.warnings`，设置 `RV_REQUIRE_COST_ESTIMATE=1` 可强制要求估价。提交后中断应使用 `rv_job_collect` 恢复，不重复提交。远程 HTTP 访问必须使用 HTTPS 反向代理。

## 示例

四个示例均为合成材料、离线生成，不含真实论文或个人数据：

- `examples/paper_explainer/`：30 秒论文讲解视频 + SRT + 引用 + QC
- `examples/graphical_abstract/`：graphical abstract 静态图
- `examples/talk_visuals/`：5 页会议报告视觉
- `examples/social_science/`：9:16 科普短视频
- `examples/live_agentscope/`：真实 AgentScope 网关 demo（`qwen-image-3.0` + `wan3.0-video-prime`，不上传本地文件）
- `examples/paper_ready_bridge/`：从 paper-ready 的 `results.json` 一键导入证据并导出 graphical abstract
  - `qwen_concept_cover.png`、`qwen_lab_cover.png`、`qwen_social_bg.png`
  - `wan3_neural_t2v.mp4`、`wan3_lab_i2v.mp4`（用 qwen-image 返回 URL 作参考图）、`wan3_social_t2v.mp4`
  - 同目录 `DEMO_NOTES.md`、`qc_report.json`、`manifest.json`

## 测试

```bash
uv run pytest -q
uv run ruff check src tests
```

```bash
uv run python benchmark/run_benchmark.py   # 三组离线红线基准
# 真实 LLM 三臂对照（需在本地 .env 设置 AGENTSCOPE_API_KEY / AGENTSCOPE_CHAT_BASE_URL）
uv run python benchmark/run_llm_three_arm.py
```

已通过：
- 35 个单元 / 集成测试；
- 四种工作流的证据校验、渲染、导出与 QC；
- MCP stdio / Streamable HTTP 自动化冒烟测试；
- 离线三组红线基准（白板 22.2% / 简单 Prompt 77.8% / 完整流程 100%）；
- 真实 LLM 三臂对照（qwen4-max：白板 36.4% / 简单 Prompt 72.7% / 完整流程 100%）。

## 成本与 usage 边界（2026-12-17 核实）

AgentScope 网关**有 usage、无实际扣费金额**，因此 `actual_cost_usd` 保持 `null`，`spent_usd` 仍明确是预估：

| 接口 | 实际观察到的 usage | 实际金额 |
|---|---|---|
| `POST /v1/chat/completions` | `promptTokens`、`completionTokens`、`totalTokens` | 无 |
| `GET /v1/tasks/{video_task_id}` | `duration`、`SR`、`video_count`、`output_video_duration`、`input_video_duration`、`fps`、`ratio`、`served_model` | 无 |
| 图片生成响应 | 当前适配器只保存 URLs / 可选 usage；未观察到 cost/billing 字段 | 无 |

复核步骤（使用本地环境变量，勿打印 Key）：
1. 用极小 prompt 调 `/chat/completions`，检查顶层 keys、`usage` 与响应头；只有 token usage，无 cost/billing/price。
2. 对已完成视频任务调 `GET /tasks/{task_id}`；`usage` 只有时长/分辨率/数量等，无金额。
3. 检查 `/models`（无价格字段）、`/openapi.json` 与 `/docs`（均 404）；本地 `media-api-hub` 文档也未提供账单/扣费接口。

**未完成项**：`actual_cost_usd` 的真实记账。阻塞原因是当前网关没有返回实际金额，也没有可用的账单 API；需要供应商控制台/账单接口或价格表配合。价格表只能估算，不能冒充实际扣费。任务 metadata 会保存 `provider_usage` 与 `cost_basis=estimated`。

## 当前边界

- 支持常见组间比较 / 相关 / 列联表 / 多结局的视觉解释，不替代专业统计咨询；
- 回归、混合模型、生存分析、贝叶斯推断等复杂统计图需用户提供已验证结果；
- 自动 claim 抽取是启发式初稿，最终必须人工核对；
- 已完成 6 个真实 AgentScope demo；完整成片级多镜头生产、成本与供应商稳定性仍需更多验证；
- 真实 LLM 三臂对照仅覆盖 qwen4-max、3 个合成摘要与自动红线审计；多模型泛化与人工成片质量评估仍需更多验证；
- Bohrium 桌面接入方式取决于其 MCP 配置能力，当前先交付 stdio / HTTP 标准 MCP。

## 引用与许可

本项目代码采用 MIT。方法学与工程设计参考了 `manhuaju-skills-pack`、`media-api-hub`、`wan3-prompt-expert`、`asset-qc-audit`、Bohrium CLI 与 `paper-ready`；详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
