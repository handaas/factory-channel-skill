# 上下游供应链与渠道关系查询（factory-channel-skill）

基于公开年报、招投标合作记录与渠道检索数据的上下游供应链分析工具，输出交互式 HTML 关系图谱、多工作表 Excel 渠道台账、Markdown 摘要速报与结构化 `data.json`。

## 一句话安装

```bash
pip install -r factory-channel-skill/requirements.txt
# （可选）配置远程服务专属环境变量；未配置时自动连接本地 handaas-mcp-server
export FACTORY_CHANNEL_MCP_URL="https://mcp.handaas.com/factory_channel/channel_insight"
export FACTORY_CHANNEL_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `FACTORY_CHANNEL_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 快速上手

### 1. 环境检查与离线样例验通（不消耗接口额度）

`--dry-run` 仅使用内置示例数据验证脚本与输出流程，不调用真实数据接口：

```bash
python3 factory-channel-skill/scripts/validate_config.py --allow-placeholders
python3 factory-channel-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir factory-channel-skill/output/dry_demo \
  --build
```

### 2. 真实上下游与渠道查询（含可选 PDF）

```bash
python3 factory-channel-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output-dir factory-channel-skill/output/case1 \
  --build --pdf

# 基于已有 data.json 重编译与质量复检
python3 factory-channel-skill/scripts/build_deliverables.py \
  --input factory-channel-skill/output/case1/data.json \
  --output-dir factory-channel-skill/output/case1 \
  --pdf

python3 factory-channel-skill/scripts/verify_gate.py --dir factory-channel-skill/output/case1
```

## 交付物清单

| 文件 | 用途 |
| --- | --- |
| `供应链上下游关系交互图谱_<主体>.html` | 离线交互式上下游关系图谱（内嵌 SVG 图表，支持 A4 打印） |
| `渠道生态与上下游网络台账_<主体>.xlsx` | 4–5 工作表 Excel 台账（总览、下游客户、上游供应商、渠道候选池与客商关联风险核查） |
| `上下游渠道速报_<主体>.md` | 精简 Markdown 摘要速报 |
| `data.json` | 清洗后的结构化上下游数据与 `quality_report` |
| `供应链上下游关系交互图谱_<主体>.pdf` | 传入 `--pdf` 时导出的 A4 PDF |
