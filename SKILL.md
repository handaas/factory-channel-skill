---
name: factory-channel-skill
description: >-
  基于公开年报披露、招投标合作记录与渠道检索数据的企业上下游供应链与渠道关系分析工具，绘制供应商与客户双翼关系图谱，统计 Top 5 集中度与高频合作客商，检测客户与供应商重合预警，并按需核查核心客商的股权关联与司法风险传导。
  输出交互式 HTML 关系图谱（支持 A4 打印与 PDF 导出）、多工作表 Excel 渠道台账、Markdown 摘要速报与结构化 data.json。
  触发词：上下游关系、供应商查询、大客户名单、渠道生态、工厂渠道、关联交易核查、供应链图谱、经销商查询。
---

# 上下游供应链与渠道关系查询（factory-channel-skill）

基于企业公开披露的前五大客户/供应商、招投标合作记录、渠道搜索结果及关联工商风控信息，还原目标企业的上下游合作网络与渠道特征。

## 1. 适用业务场景

- **上下游生态摸底**：梳理目标企业已公开的上游供应商与下游客户名单，计算头部客商集中度与重复合作频次，识别供应链依赖结构与区域聚集特征。
- **双角色客商与关联交易初筛**：自动检出同时出现在客户与供应商名单中的重合主体（提示委托加工、贸易往来或集团内关联交易核查），按需核对重点客商的股权/高管关联与司法风险传导。
- **渠道商与制造伙伴检索**：按产品或行业关键词结合地区检索渠道候选池，辅助渠道拓展与同业分布观察。

## 2. 支持的查询模式与命令参数示例

```bash
# 1. 按企业分析上下游供应商/客户网络与关联风险核查
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output-dir <输出目录> \
  --build

# 同步导出 A4 PDF
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 3 \
  --output-dir <输出目录> \
  --build --pdf

# 2. 按产品关键词与地区检索渠道候选企业
python3 <SKILL_DIR>/scripts/collect_data.py \
  --search "工业机器人" \
  --address "广东省" \
  --max-pages 2 \
  --output-dir <输出目录> \
  --build

# 可选参数：
#   --basic-only       仅采集基础上下游与渠道概览
#   --no-deep-probe    关闭核心客商隐性关联与司法风险传导核查
#   --probe-top N      控制客商关联核查上限（默认 10）

# 离线样例验证（不消耗接口额度）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir <输出目录> \
  --build
```

已有 `data.json` 时可单独编译与复检：

```bash
python3 <SKILL_DIR>/scripts/build_deliverables.py --input <输出目录>/data.json --output-dir <输出目录> [--pdf]
python3 <SKILL_DIR>/scripts/verify_gate.py --dir <输出目录>
```

## 3. 交付物清单及用途

| 文件名 | 用途 |
| --- | --- |
| `供应链上下游关系交互图谱_<主体>.html` | 离线交互式 HTML 图谱看板，展示双翼星型上下游关系、重合客商预警、高频合作客商与关联风险核查，支持 A4 打印 |
| `渠道生态与上下游网络台账_<主体>.xlsx` | 4–5 工作表 Excel 台账（含 `渠道同行位置总览`、`下游客户生态名录`、`上游供应商生态名录`、`渠道搜索候选池`、`客商关联关系与风险核查`（启用时）） |
| `上下游渠道速报_<主体>.md` | 适合业务团队同步的 Markdown 摘要速报 |
| `data.json` | 清洗后的结构化上下游数据与 `quality_report` |
| `供应链上下游关系交互图谱_<主体>.pdf` | 传入 `--pdf` 时导出的 A4 PDF |

## 4. 数据口径与边界

- **公开披露范围**：非上市公司或未公开披露的商业合同未完全纳入，统计结果仅反映已公开可追溯的核心合作网络；清洗步骤自动剔除混入的电话号码、无意义简称及重复别名。
- **关键词检索边界**：渠道关键词命中仅代表披露字段出现字面匹配，不单独证明主营该产品或存在正式代理授权关系。
- **空值约定**：`-` 表示未披露，`0` 表示确认为零。

## 5. 运行依赖与配置说明

- **运行环境**：Python 3.10+、Node.js（预渲染离线 SVG 图表）；导出 PDF 需 Chromium 或 Playwright。执行 `pip install -r factory-channel-skill/requirements.txt` 安装依赖。
- **服务配置**：远程模式配置专属环境变量 `FACTORY_CHANNEL_MCP_URL` 与 `FACTORY_CHANNEL_MCP_TOKEN`；未配置时自动连接本地 `handaas-mcp-server/factory-channel-mcp-server/server/mcp_server.py`。
- **凭证安全**：令牌仅通过受控环境变量或客户端密钥设置注入，切勿提交到 Git 仓库、写入 URL 或打印到日志中。

详见 [交付物规范](references/deliverable-spec.md) 与 [接口参考](references/mcp-tools-reference.md)。
