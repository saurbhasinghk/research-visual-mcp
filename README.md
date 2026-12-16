# research-visual-mcp

**把论文、摘要和实验材料变成可审核的科研视觉内容：论文解释视频、graphical abstract / 期刊封面、会议报告视觉、招新 / 科普短视频。**

它是一个本地 **MCP Server**，不是“让 AI 随便画科研图”的提示词集合。核心流程是：

> 文献 / 材料 → 证据账本 → 分镜与旁白 → 真实图表 / 代码示意图 / 装饰性 B-roll → 付费生产确认 → QC → 带引用和 AI 披露的导出

## 已实现

| 工作流 | 默认规格 | 产出 |
|---|---|---|
| `paper_explainer` | 60–180s，16:9 | 论文讲解视频、字幕、引用、真实图表、代码示意图、装饰 B-roll |
| `graphical_abstract` | 16:9 / 4:3 / 1:1 | graphical abstract、期刊封面、会议海报；PNG/PDF/SVG |
| `talk_visuals` | 16:9 | 标题页、章节页、图表页、转场、结束页 |
| `social_science` | 30–60s，9:16 | 招新 / 科普短视频、钩子、短句字幕、平台安全区 |

当前版本已完成 **17 个 MCP 工具**、四种工作流 preset、离线 fixture 端到端、MCP stdio 与 Streamable HTTP 冒烟测试。已通过 AgentScope 网关完成 6 个真实 demo（`qwen-image-3.0` × 3、`wan3.0-video-prime` × 3，全程未调用上传接口）。注：`wan3.0-video` 在当前网关返回 `ASP.BIZ.MODEL_PRICE_NOT_FOUND`，因此真实 demo 使用可用的 `wan3.0-video-prime`。

## 科研准确性红线

1. **证据先生成，画面后生成**：没有 evidence ledger 不能进入分镜 / 生产；
2. 每条旁白、屏幕文字、数字和单位必须映射到 `CLAIM-*` 与来源页码 / 段落；
3. 真实数据图、论文图表、显微镜 / 凝胶 / 分子结构默认禁止 AI 重绘；
4. 数据图、公式、流程图优先用代码确定性渲染；
5. AI 生成图只用于装饰 / 概念性 B-roll，必须在 manifest 与成片中标注；
6. 不编造引用、作者、数据集、实验结果或因果结论；
7. 人工检查点：证据账本 → 分镜 → 试片资产 → 成片；
8. 导出必须带来源清单、引用、许可证、校验和与 AI 披露。

## MCP 工具

### 项目与证据
- `rv_init_project` / `rv_list_projects` / `rv_get_project`
- `rv_ingest_sources`：支持 `file`、`text`、`doi`、`url`、`bohr_pdf`
- `rv_build_evidence`

### 分镜与渲染
- `rv_create_storyboard` / `rv_validate_storyboard`
- `rv_render_diagram`：`bar` / `line` / `scatter` / `flowchart` / `text_card`

### 付费生产安全闸门
- `rv_preview_job`：只预览，不调用供应商
- `rv_confirm_job`：一次性确认码绑定任务指纹
- `rv_run_job`：提交已确认任务
- `rv_job_status` / `rv_job_collect` / `rv_job_cancel` / `rv_job_audit`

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
```

端点：`http://127.0.0.1:8765/mcp`。默认只监听 localhost；对外暴露前必须加认证反向代理。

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

所有付费任务都受 `RV_MAX_JOB_USD` 与项目 `budget_usd` 限制；提交后中断应使用 `rv_job_collect` 恢复，不重复提交。

## 示例

四个示例均为合成材料、离线生成，不含真实论文或个人数据：

- `examples/paper_explainer/`：30 秒论文讲解视频 + SRT + 引用 + QC
- `examples/graphical_abstract/`：graphical abstract 静态图
- `examples/talk_visuals/`：5 页会议报告视觉
- `examples/social_science/`：9:16 科普短视频
- `examples/live_agentscope/`：真实 AgentScope 网关 demo（`qwen-image-3.0` + `wan3.0-video-prime`，不上传本地文件）
  - `qwen_concept_cover.png`、`qwen_lab_cover.png`、`qwen_social_bg.png`
  - `wan3_neural_t2v.mp4`、`wan3_lab_i2v.mp4`（用 qwen-image 返回 URL 作参考图）、`wan3_social_t2v.mp4`
  - 同目录 `DEMO_NOTES.md`、`qc_report.json`、`manifest.json`

## 测试

```bash
uv run pytest -q
uv run ruff check src tests
```

已通过：
- 14 个单元 / 集成测试；
- 四种工作流的证据校验、渲染、导出与 QC；
- MCP stdio 工具链；
- MCP Streamable HTTP 工具列表与调用。

## 当前边界

- 支持常见组间比较 / 相关 / 列联表 / 多结局的视觉解释，不替代专业统计咨询；
- 回归、混合模型、生存分析、贝叶斯推断等复杂统计图需用户提供已验证结果；
- 自动 claim 抽取是启发式初稿，最终必须人工核对；
- 已完成 6 个真实 AgentScope demo；完整成片级多镜头生产、成本与供应商稳定性仍需更多验证；
- Bohrium 桌面接入方式取决于其 MCP 配置能力，当前先交付 stdio / HTTP 标准 MCP。

## 引用与许可

本项目代码采用 MIT。方法学与工程设计参考了 `manhuaju-skills-pack`、`media-api-hub`、`wan3-prompt-expert`、`asset-qc-audit`、Bohrium CLI 与 `paper-ready`；详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
