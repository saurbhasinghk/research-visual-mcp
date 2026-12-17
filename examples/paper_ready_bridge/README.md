# paper-ready bridge demo

把 `paper-ready` 的 `results.json` 直接导入 `research-visual-mcp` 的证据账本，并导出一张可审核的 graphical abstract。

```bash
python examples/paper_ready_bridge/run_bridge_demo.py \
  --results ../paper-ready/examples/demo/out/results.json
```

脚本会：
1. 以 `{"type": "paper_ready", "path": "..."}` 导入 `results.json`（中英文结果段落 → claims，PNG 图表 → evidence figure）；
2. 生成并校验 `graphical_abstract` 分镜；
3. 导出 PNG/PDF、引用、AI 披露、QC 报告与 manifest，并打印 validates/QC 结果。

> 只用本地合成/脱敏数据；不会上传任何文件。
