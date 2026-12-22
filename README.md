# 上下游供应链与渠道关系查询（factory-channel-skill）

基于公开渠道名录、招投标合作记录、经营关系图谱与工商司法数据的企业上下游供应链、渠道寻源与竞品对标分析工具。支持四大业务场景（企业上下游图谱、渠道寻源与经销商评分、供应链深度审计、竞品供应链横向对标），按场景精准交付离线交互 HTML 看板、可编辑 Word 专报（含 2x 高清图表与彩色「数据洞察」）、多工作表 Excel 台账与结构化 `data.json`。

## 一句话安装

### 给智能体的一句话安装指引（旷湖 SKILL 平台）

将下方整段复制给你的 AI 智能体，仅替换最后一行的 Token 即可完成安装、配置并按需正式执行真实查询：

```text
请帮我安装并配置 factory-channel-skill：
1. 阅读并遵循本 Skill 的 SKILL.md 与 README.md，仓库地址按网络环境二选一：
   国外环境：https://github.com/handaas/factory-channel-skill
   国内环境：https://gitee.com/handaas/factory-channel-skill
   按当前环境规范安装到实际包含 SKILL.md 的目录；保留已有配置，不默认全局注册。
2. 使用旷湖 SKILL 平台在线 MCP：配置 FACTORY_CHANNEL_MCP_URL（默认地址 https://mcp.handaas.com/factory_channel/channel_insight，平台返回地址优先）；不部署本地 MCP，不索要 INTEGRATOR_ID / SECRET_ID / SECRET_KEY。
3. 将下方提供的完整 FACTORY_CHANNEL_MCP_TOKEN 仅作为本 Skill 专属环境变量 FACTORY_CHANNEL_MCP_TOKEN 注入运行 Python 的进程，不要配置或复用其他共享或跨 Skill 令牌变量；环境变量必须真正到达该进程，原样保留逗号等字符，不拆分、不解码、不放进 URL、不手动加 Bearer，不写入仓库、README、SKILL.md、示例配置、报告或终端历史，也不回显 Token 或原始鉴权错误。
4. 按本指引正式执行真实查询：使用 collect_data.py --build 按业务场景生成 离线交互 HTML 看板、Word 专报（.docx）、Excel 台账（.xlsx）、结构化 data.json，并通过 verify_gate.py 完成交付质量验收。安装依赖后在 Skill 目录运行 scripts/install_charts.py 校验离线 ECharts（隔离网络可用 --from-dir 指定本地资源目录），生成离线图表需要 Node.js，Word 高清图谱嵌入需本机可用 Chromium / Chrome / Edge。
5. 仅返回脱敏结果：安装目录、服务连接与工具元数据状态、真实查询数据范围与交付文件路径；缺少地址或 Token 时明确指出缺失项。

FACTORY_CHANNEL_MCP_TOKEN：<在此粘贴本人在旷湖 SKILL 平台获取的 factory-channel-skill 专属完整 Token>
```

### 命令行手动安装与环境变量配置

```bash
python3 -m pip install -r factory-channel-skill/requirements.txt
python3 factory-channel-skill/scripts/install_charts.py

# （可选）配置远程在线 MCP 服务地址与专属令牌；未配置时自动连接本地 handaas-mcp-server
export FACTORY_CHANNEL_MCP_URL="https://mcp.handaas.com/factory_channel/channel_insight"
export FACTORY_CHANNEL_MCP_TOKEN="<你的专属令牌>"
```

独立检出时从 Skill 根目录运行同一组命令，路径去掉前面的 `factory-channel-skill/` 前缀即可。隔离网络可用 `python3 scripts/install_charts.py --from-dir <本地图表资源目录>` 校验并安装 ECharts 及许可证；图表生成和成品查看均支持离线。

> **令牌安全提示**：专属 `FACTORY_CHANNEL_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 运行环境与接入说明

- **运行依赖**：Python 3.10+（核心依赖见 [requirements.txt](requirements.txt)）；Node.js（推荐当前 LTS，用于本地 ECharts 静态 SVG 预渲染及 HTML 内联脚本校验；查看已生成成品无需 Node.js）；Word 专报依赖 `python-docx` 与 `Pillow`（本地生成 A4 场景封面插图），2x 高清图表通过 Playwright Chromium 或本机 Chrome / Edge 确定性软件渲染；若尚未安装浏览器，可执行 `python3 -m playwright install chromium`。
- **远程在线接入（推荐）**：在运行 Python 的进程中注入 `FACTORY_CHANNEL_MCP_URL` 与 `FACTORY_CHANNEL_MCP_TOKEN`；客户端直接读取进程环境变量，不从 Skill 目录配置文件读取密钥。接入后可运行 `python3 scripts/validate_config.py --allow-placeholders` 与 `python3 scripts/mcp_client.py ping` 核验连通与工具元数据。
- **本地 STDIO 联调（可选）**：未配置远程 URL 时，通过 `scripts/mcp_server_wrapper.py` 自动拉起相邻仓库 `handaas-mcp-server` 下的专属服务；网关凭据保留在服务端 `.env` 中（可用 `HANDAAS_MCP_SERVER_ROOT` 与 `HANDAAS_UNIFIED_ENV` 指定路径），本 Skill 不读取、不复制、不打印密钥。
- **查询边界与质量口径**：传入 `--dry-run` 仅使用离线样例验证链路、不消耗接口额度；省略 `--dry-run` 且连接配置就绪时将发起真实业务查询。所有示例命令中的 `output/` 路径均为本机输出目录，不包含在远端 Git 仓库中；`data.json` 在 `data_source.quality_report` 中分列章节覆盖率（`section_coverage_pct`）、各范围明细覆盖（`detail_coverage`）与字段完整率（`field_completeness`），并在 `data_source.call_usage` 记录调用统计与 `BILLING_UNKNOWN` 保护状态；分页与断点环境变量支持 `HANDAAS_TAIL_PAGES`（0–10，调整满足条件时的尾页补采上限）、`HANDAAS_STRATIFIED_PAGES=1`（超百页大样本场景按位置分段抽样）、`HANDAAS_CHECKPOINT_BATCH`（同自然日同条件复用已校验分页断点，存放在本机 `output/.page-checkpoints/`）。
- **Word 跨平台版式与零截断门禁**：Word 专报采用场景化 A4 全出血封面、跨平台无衬线字体回退链（`微软雅黑` → `PingFang SC` / `Noto Sans CJK SC`，避免 macOS/Linux 字体变形）与分句完整性保护；每次构建由 `scripts/verify_gate.py` 自动核验文件组合、图文一致、括号闭合、无截断残尾与零内部工程术语泄露。

## 快速上手

### 1. 环境检查与离线样例验通（不消耗接口额度）

`--dry-run` 仅使用内置示例数据验证全部 4 种模式脚本与输出流程，不调用真实数据接口：

```bash
python3 factory-channel-skill/scripts/validate_config.py --allow-placeholders

# 企业上下游图谱（默认模式：HTML看板 + Word + data.json）
python3 factory-channel-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" --dry-run \
  --output-dir factory-channel-skill/output/dry_demo --build

# 渠道寻源（Word + Excel + data.json）
python3 factory-channel-skill/scripts/collect_data.py \
  --mode search --search "光伏逆变器" --dry-run \
  --output-dir factory-channel-skill/output/dry_search --build
```

### 2. 四大业务场景实采命令

```bash
# 场景 1：单企上下游关系图谱 + 客商关联与双轨司法风控（HTML看板 + Word + data.json）
python3 factory-channel-skill/scripts/collect_data.py \
  --enterprise "比亚迪股份有限公司" \
  --max-pages 6 --page-size 20 \
  --output-dir factory-channel-skill/output/channel_byd \
  --build

# 场景 2：渠道寻源与 Top 8 候选经销商深度尽调评分（Word + Excel + data.json）
python3 factory-channel-skill/scripts/collect_data.py \
  --mode search --search "光伏逆变器" \
  --max-pages 6 --page-size 20 --audit-top 8 \
  --output-dir factory-channel-skill/output/channel_search_pv_inverter \
  --build

# 场景 3：供应链深度审计（Word + Excel + data.json）
python3 factory-channel-skill/scripts/collect_data.py \
  --mode supply_audit --enterprise "深圳迈瑞生物医疗电子股份有限公司" \
  --max-pages 6 --page-size 50 --probe-top 8 \
  --output-dir factory-channel-skill/output/channel_audit_mindray \
  --build

# 场景 4：多企业竞品供应链与重合客群横向对标（HTML看板 + Word + data.json）
python3 factory-channel-skill/scripts/collect_data.py \
  --compare "深圳迈瑞生物医疗电子股份有限公司,上海联影医疗科技股份有限公司" \
  --max-pages 6 --page-size 50 \
  --output-dir factory-channel-skill/output/channel_compare_mindray_uih \
  --build

# 基于已有 data.json 重编译与质量检查
python3 factory-channel-skill/scripts/build_deliverables.py \
  --input factory-channel-skill/output/channel_byd/data.json \
  --output-dir factory-channel-skill/output/channel_byd
python3 factory-channel-skill/scripts/verify_gate.py factory-channel-skill/output/channel_byd
```

渠道搜索可用 `HANDAAS_STRATIFIED_PAGES=1` 启用分层取页。至少有 100 个结果页、本次预算至少 3 页且每个分段至少覆盖 3 页时，按来源返回顺序分段取页。下游客户审计与企业对标分别报告标讯客户明细条数、明细中的客户数和合并经营关系后的分析主体数。

渠道寻源可叠加 `--address "广东省" --channel-trade-type 外贸`，也可提交 `内贸` 或 `全部`。报告记录实际提交的销售模式条件和来源披露总量，名单的内外贸归类需逐家核验。`--max-pages` 控制检索页数，加 `--no-deep-probe` 可仅采集渠道清单。

## 分场景交付物清单

**HTML 阅读顺序**　单家企业从客户、供应商和重复合作记录展开，同一企业兼具采购与供应身份时单列。渠道比较按共同客户、共同供应商与地区分布展开。只有一方样本可见的往来记录保留样本说明，避免写成独家合作。

全场景严格按场景格式清单输出交付文件。全部 4 种模式的 Word 专报采用以下报告格式：A4 独立封面（首页隐藏页眉、页脚）、正文使用微软雅黑、报告开头的「数据洞察」、2x 高清嵌入式图表及文末附录（`附录一：口径与边界` + `附录二：指标口径与专业术语注释`），并由 `verify_gate.py` 检查文件格式、章节、图表和数据一致性（对 `enterprise` / `compare` 含 HTML 看板的场景同步执行 `node --check` JS 语法校验）。

| 场景模式 | 产出文件 | 核心用途 |
| --- | --- | --- |
| **企业上下游图谱（`enterprise`）** | `供应链上下游关系交互图谱_*.html`、`供应链上下游与渠道分析专报_*.docx`、`data.json` | 离线交互拓扑图谱看板 + Word 专报（含高清图表与「数据洞察」）+ 结构化数据包 |
| **竞品供应链对标（`compare`）** | `竞品供应链与渠道对标看板_*.html`、`竞品供应链与渠道对标专报_*.docx`、`data.json` | 竞品交锋筛选/展开看板 + Word 专报（含重合客群对照与高清图表）+ 结构化数据包 |
| **供应链深度审计（`supply_audit`）** | `供应链深度审计与风控专报_*.docx`、`供应链深度审计与客商风控台账_*.xlsx`、`data.json` | Word 专报（含 2x 高清图表与双轨风控）+ 5 表 Excel 台账 + 结构化数据包 |
| **渠道寻源与筛选（`search`）** | `渠道寻源与经销商尽调专报_*.docx`、`渠道寻源与经销商评分台账_*.xlsx`、`data.json` | Word 专报（含 2x 高清图表与准入短名单）+ 4 表 Excel 台账 + 结构化数据包 |

### 快速查看示例交付物

全部业务场景示例成品已整理在 [examples/README.md](examples/README.md)，点击下方链接可直接快速查看：

| 示例场景 | 模式 | 快速查看 |
| --- | --- | --- |
| 深圳迈瑞生物医疗电子股份有限公司 供应链深度审计与客商风控报告 | `supply_audit` | [Word](examples/channel_audit_mindray/供应链深度审计与风控专报_深圳迈瑞生物医疗电子股份有限公司.docx) · [Excel](examples/channel_audit_mindray/供应链深度审计与客商风控台账_深圳迈瑞生物医疗电子股份有限公司.xlsx) · [JSON](examples/channel_audit_mindray/data.json) · [说明](examples/channel_audit_mindray/README.md) |
| 比亚迪股份有限公司 企业规模同行基准报告 | `enterprise` | [HTML](examples/channel_byd/供应链上下游关系交互图谱_比亚迪股份有限公司.html) · [Word](examples/channel_byd/供应链上下游与渠道分析专报_比亚迪股份有限公司.docx) · [JSON](examples/channel_byd/data.json) · [说明](examples/channel_byd/README.md) |
| 迈瑞 vs 联影 竞品供应链与渠道对标报告 | `compare` | [HTML](examples/channel_compare_mindray_uih/竞品供应链与渠道对标看板_迈瑞_vs_联影.html) · [Word](examples/channel_compare_mindray_uih/竞品供应链与渠道对标专报_迈瑞_vs_联影.docx) · [JSON](examples/channel_compare_mindray_uih/data.json) · [说明](examples/channel_compare_mindray_uih/README.md) |
| 光伏逆变器 渠道寻源与经销商筛选报告 | `search` | [Word](examples/channel_search_pv_inverter/渠道寻源与经销商尽调专报_光伏逆变器.docx) · [Excel](examples/channel_search_pv_inverter/渠道寻源与经销商评分台账_光伏逆变器.xlsx) · [JSON](examples/channel_search_pv_inverter/data.json) · [说明](examples/channel_search_pv_inverter/README.md) |

## 目录结构与延伸阅读

```text
factory-channel-skill/
├── README.md                      # 安装、配置与使用指南
├── PRODUCT_README.md              # 面向业务用户的产品介绍与场景说明
├── SKILL.md                       # 智能体使用契约、场景路由与写作规范
├── requirements.txt               # 本 Skill 独立运行依赖
├── agents/openai.yaml             # 智能体元数据定义
├── assets/config.example.json     # 脱敏示例配置
├── examples/                      # 业务场景示例交付物与说明（见 examples/README.md）
├── references/
│   ├── deliverable-spec.md        # 交付物规范与数据口径
│   └── mcp-tools-reference.md     # MCP 工具参考 — factory-channel-mcp-server
└── scripts/
    ├── collect_data.py            # 数据采集、清洗、建模与 data.json 生成
    ├── build_deliverables.py      # 按场景清单离线编译交付物
    ├── verify_gate.py             # 交付物结构、图文、零截断与防泄露门禁
    ├── install_charts.py          # 离线 ECharts 校验与安装
    ├── mcp_client.py              # 专属单域 MCP 客户端
    ├── validate_config.py         # 环境与配置自检
    └── mcp_server_wrapper.py      # 本地 STDIO 服务安全启动器
```

- [使用流程、意图路由与执行契约（SKILL.md）](SKILL.md)
- [产品介绍与业务场景说明（PRODUCT_README.md）](PRODUCT_README.md)
- [业务场景示例交付物总览（examples/README.md）](examples/README.md)
- [`factory-channel-skill` 交付物规范与数据口径](references/deliverable-spec.md)
- [MCP 工具参考 — factory-channel-mcp-server](references/mcp-tools-reference.md)
