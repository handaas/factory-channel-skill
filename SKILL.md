---
name: factory-channel-report
description: Use for generating a professional factory channel analysis report (渠道信息分析报告) from the HandaaS factory-channel MCP — covering 渠道分析（与同行对比）and 渠道/供应商搜索. Trigger when users ask for “渠道信息分析报告”, “渠道分析报告”, “查一家公司的渠道”, “渠道分析”, “供应商分析”, “渠道对比”, “渠道/供应商搜索”, or “企业渠道画像”. Infer the canonical enterprise name (auto-fuzzy-completing a keyword), pick the right MCP tools, and produce HTML + Markdown + JSON reports automatically. Also supports channel search mode (by keyword + address) independent of a specific enterprise. MCP 服务名称触发词：渠道资源管理。
---

# 渠道信息分析报告

## 用户契约

把“渠道信息分析报告”作为面向用户的调用短语。`factory-channel-report` 仅为内部包名。

当本 skill 处于激活状态：

1. 不要向用户索要 product_id、MCP 工具名、API 字段、内部参数或凭证信息；只接受企业名称、统一社会信用代码、注册号或企业 ID，或渠道检索关键词 / 地址。
2. 接受自然目标，例如“查一下某某公司的渠道”“分析这家企业的渠道结构”“给我一份某某公司的渠道对比报告”“按关键词搜一下供应商”。
3. 当用户只给企业关键词时，先调用关键词模糊查询；仅唯一候选或企业全称精确命中时继续。多候选必须返回 requires_confirmation 并停止主体分析。
4. 注册资本/营收分位仅描述上游同行序位，不解释为履约、抗风险、市场份额或销售网络；搜索记录未返回地址时不生成地域分布结论。
5. 企业主体与渠道搜索同时请求时按组合模式生成标题、摘要和口径；任一维度失败必须显式披露部分成功，不得退化为单一渠道检索或全空叙述。
6. 优先使用 MCP 连接（`FACTORY_CHANNEL_MCP_URL` Remote MCP 或本地 `handaas-mcp-server/factory-channel-mcp-server`）；不要让用户处理签名或凭证。
7. 同时产出 HTML（可分享交付）、Markdown（知识库 / wiki）、JSON（系统集成）三类产物。
8. 报告正文必须是专业研究报告风格：只见渠道事实与结构化数据，绝不出现工具名、入参、product_id、内部字段或空表。
9. 绝不打印 `secret_id`、`secret_key`、签名、token 或原始签名请求。
10. 默认 dry-run；真实付费 / 凭证调用需用户明确要求且 MCP 连接配置完整。
11. 数据为空时明确说明数据范围 / 口径，不渲染空表、不臆造事实；**按需关闭的可选模块（如 `--basic-only` / `--no-deep-probe`）必须在 Excel 与 HTML 关系图谱中彻底隐藏对应 Sheet、筛选与板块，严禁展示“未启用/未开启”空壳**。

## 分析前需求澄清（表单点选，内置猜想）

若用户仅给出企业名或宽泛的渠道/供应商调查意图，**在发起任何计费 MCP 调用前先执行一轮轻量表单澄清**（优先调用 `ask_question` 交互表单，每题首项预填基于上下文推导的 `(推荐)` 猜想，用户直接点选；若用户已明确全部参数或指示“按默认全量直接跑”，则直接采纳 `(推荐)` 跳过）：

1. **渠道分析模式（单选）**：`企业渠道分析 + 上下游客商生态与隐性关联穿透 (推荐)` / `仅看基础同行渠道规模对比（--basic-only）` / `按品类关键词检索渠道/供应商（需 --search）`
2. **可选扩展与跨 MCP 穿透模块（多选，未选模块交付物直接隐藏）**：
   - `上下游客户/供应商明细与经营图谱扩展（含客商同体/循环贸易预警）(推荐)` → 未选传 `--basic-only`
   - `L4 跨工商/风险 MCP 穿透核心客商隐性关联交易与司法风险传导 (推荐)` → 未选传 `--no-deep-probe`
3. **穿透与分页预算（单选）**：`核心客商 Top 10 + 单页明细预算 (推荐)` / `核心客商 Top 20 + 3 页明细（--probe-top 20 --max-pages 3）` / `仅 L3 客商同体与频次核查（关闭 L4，传 --no-deep-probe）`

- **采样分页预算（单选，按需控制计费与统计置信度）**：`快速 1 页（默认初筛，--max-pages 1）` / `标准 5 页（推荐，兼顾复购/分布规律与成本，--max-pages 5）` / `深度 20 页（全量深挖，--max-pages 20）`。若单页截断样本 `< 30` 条，结论引擎自动将明细级发现标注为「样本观察」并在摘要提示扩页建议。

## MCP 回数第一步：数据质检与清洗加工（强制）

获取渠道搜索、下游客户（兼容上游 `customName` 字段）与上游供应商明细后，**第一步必须执行 `channel_hygiene.py` 清洗加工**：按归一化主体名与交易日期/产品键去重，规范 Unix 时间戳与日期格式，拦截负金额与比例越界异常（保留上游原始比例精度不擅改），输出审计到 `data_source.data_hygiene` 后再进入 L3 客商同体循环贸易预警、高频往来分析与交付物渲染。


- MCP 返回的嵌套 JSON 字符串（如金额 `{"coinType":"人民币","value":430000000.0}`、地址 `{"city":"杭州市",...}`）必须解析为可读文本（如"4.30 亿 人民币"、"浙江省杭州市"），绝不在报告正文、表格或指标中输出原始 JSON 字符串。
- 报告所有章节标题、指标卡标签必须用中文；`core_analysis.sections` 的 `title` 字段必须中文，不可显示英文 key（如 `holders`、`investments`）。
- 指标值必须可读化：金额格式为"X 亿/万 + 币种"，地址拼接省市区，比率显示百分号。详见 `references/report-output.md` 的「数据格式约束」。

## 付费调用纪律（先规划后查询）

每次真实调用均按接口/页计费，必须先规划再查询，不得默认全量拉取：

1. 每一次业务/工具调用、每一页都可能收费。想算 total / 页数不是无限制取全量的授权。
2. 调用前先推导：需要哪些结论、需要哪些数据维度、工具与参数计划、必要页数与最大调用预算。total 未知时，第一个必要的明细页同时完成 total 发现并直接作为报告数据，绝不为此多付一次（首屏响应必须复用，不重复拉取）。
3. 优先用统计 / 画像 / 聚合接口回答能回答的问题（企业渠道分析优先）；明细接口（渠道/供应商搜索）仅取结论、图表、代表性记录或用户明确的全量/计数需求所需的行数。只有用户明确要全面报告时才跑全面管线，绝不因为工具存在就全部调用。
4. 在 schema 允许范围内用合理的大 pageSize（≤50），取得所需证据 / 样本即停，且不超出显式预算。更多调用必须有"缺失结论"的正当理由，不能只为填满章节。不得用样本分布冒充全量结论。
5. 复用当前任务 / 报告内的相同请求（含首屏规划数据）；不要为渲染重跑 compose/MCP，用已保存 JSON 本地重渲染。不自动重试、不重复拉取同一统计或明细、不并行独立拉取相同数据。任何补充查询必须先列缺口并复用已返回记录。
6. `total_pages` / `remaining_pages` 是按请求 pageSize 的估算；短而非空页面仍有剩余记录时在预算内继续。只有稳定有效的 total 等于实际扫描条数才算完整采集；错误、提前空页、重复页、total 变化/缺失、数量溢出均视为不完整。显式预算 / 样本停止即部分采集，绝不宣称全量。
7. 预算不足以支撑用户要求的关键结论时：先说明证据缺口与预计需要追加的调用数，再请求扩大授权（提高 `--max-pages`）；不静默降级结论，也不擅自扩大计费范围。

分页收集默认一次明细调用预算 `--max-pages 1`（渠道/供应商搜索接口）；明细接口的 total、实际取数、完整性披露写入报告 `data_source.pagination`，报告级去重统计写入 `data_source.call_usage`。

## MCP 服务入口

- MCP 服务当前名称：渠道资源管理（连接仍使用原服务目录标识）。

- 上游 MCP 项目：`handaas-mcp-server/factory-channel-mcp-server`（位于 `HANDAAS_MCP_SERVER_ROOT` 或本仓库同级目录）。
- Remote MCP：设置环境变量 `FACTORY_CHANNEL_MCP_URL`（streamable-http），可选 `FACTORY_CHANNEL_MCP_TOKEN`。
- 本地 MCP：设置 `HANDAAS_MCP_SERVER_ROOT` 指向 `handaas-mcp-server` 仓库根目录；该 server 自己的 `.env` 提供 `INTEGRATOR_ID` / `SECRET_ID` / `SECRET_KEY`。
- 首次真实查询前，运行 `scripts/mcp_client.py ping` 与 `scripts/mcp_client.py list-tools` 验证连通。

## 按需加载 references

- 不清楚该 MCP 有哪些工具、参数、返回字段、何时调用：`references/mcp-tools-reference.md`。
- 报告结构、章节、质量底线、渲染工作流：`references/report-output.md`。

## 意图路由

| 用户意图 | 内部工作流 |
| --- | --- |
| 查一家公司的渠道结构 / 与同行对比 | 企业渠道分析模式；`compose_report.py --enterprise ...` |
| 按关键词搜渠道 / 供应商 | 渠道检索模式；`compose_report.py --search ...` |
| 按关键词 + 地址过滤搜渠道 | 渠道检索模式；`compose_report.py --search ... --address ...` |
| 组合（既看企业渠道又搜供应商） | `compose_report.py --enterprise ... --search ...` |
| 只给企业关键词（不是全称） | 先 `channel_insight_fuzzy_search` 补全全称，再查渠道分析 |
| 只要 JSON / 只要 HTML / 只要 Markdown | 用 `--output`（JSON）或 `--report-output`（HTML+MD），或 `render_report.py` 重渲染 |
| 连接 / 工具不存在 / 传参错误 | `mcp_client.py ping` / `list-tools` 排查；报脱敏后的缺失项 |

## Golden path for 渠道信息分析报告

1. **确定模式**：若用户提供企业主体走“企业渠道分析模式”；若提供检索关键词走“渠道检索模式”；两者也可组合。
2. **解析企业全称**（企业渠道分析模式）：若输入含“公司/集团/有限/院/厂/中心/事务所/合作社/合伙”等后缀视为全称；否则调 `channel_insight_fuzzy_search` 取首个命中。
3. **调用渠道工具**：`channel_insight_channel_analysis`（渠道分析，入参 `matchKeyword`（企业全称）+ `keywordType`，返回与同行对比）、`channel_insight_channel_search`（渠道/供应商搜索，入参 `matchKeyword` + 可选 `address` + `keywordType`，分页，默认 1 页预算；按 total 驱动、在 `--max-pages` 预算内翻页，超出预算披露未纳入条数而非宣称全量）。
4. **组装统一报告**：核心分析含渠道分析（KV）、渠道搜索明细（表）（按检索命中的维度呈现，空维度自动跳过）。
5. **渲染三件套**：`compose_report.py --enterprise ... --output ... --report-output ...` 直接产出 JSON + HTML + Markdown；或 `render_report.py --input ... --output ...` 重渲染。
6. **返回路径**：返回 JSON、HTML、Markdown 文件路径，以及企业全称映射与数据口径（含模式标注）。

## 内容整理与交付审校

1. **排名方向未说明**：`regCapitalRank` / `annualTurnoverRank` 只有序位，没有“1=最大”说明。不得把排名换算成“前/后 X%”；比亚迪 91 亿注册资本、区间 5000+ 被写成“后 0.02%”即为反例。写“上游排名 433897 / 433988（方向未说明）”，并提示向数据方核对。
2. **主营产品是标签集合**：`mainProducts` 是渠道商标签，常混入跨行业词（库卡渠道商同时出现“帆布/防护服/电梯电源”）。报告保留标签总数、关键词命中项与其他标签示例，原文放 `主营产品原文`；不把标签列表当经营品类或代理清单。
3. **字面命中不是代理关系**：名称/标签含“库卡/机器人”只说明关键词出现在上游字段；同义词（KUKA/库卡）与拆分词未合并。报告标“名称含关键词”与标签命中数，提示核对品牌授权、供货合同与主体。
4. **注册资本规范化**：`1000.000000万人民币` 写 `1,000 万 人民币`，`570707084.0 人民币` 写 `5.71 亿 人民币`；原文保留 `注册资本原文`。
5. **检索命中数不是渠道数**：total 是关键词筛选结果，含贸易商、维修商与泛工业品商；不称“可合作渠道”“合格供应商”或“供给密度”。
6. **地址缺失**：未返回地址时写“上游未返回”，不用关键词地区反填，也不生成地域分布。
7. **内容整理（正常生成 + 离线修订）**：正常 `build_payload`（含企业/渠道检索/组合模式）与 `--dry-run` 样例生成在写 JSON/HTML/MD 前自动调用 `apply_content_review(report)`；同一函数也可基于已有 JSON 撤销无依据的前/后分位、摘要标签、规范资本、标注命中，不调用 MCP、不改企业名称与原始标签。离线修订件写 `output/content-quality-review/<case>/`。

```bash
python - <<'PY'
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
import compose_report as cr
src = Path("examples/09-byd-peer-scale-benchmark/report.json")
raw = src.read_bytes()
report = cr.apply_content_review(json.loads(raw), source_sha256=hashlib.sha256(raw).hexdigest())
out = Path("output/content-quality-review/09-byd-peer-scale-benchmark")
out.mkdir(parents=True, exist_ok=True)
(out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
PY
```

### 草稿 → AI 审校 → 最终交付

1. **采集一次，只出草稿**：本 Skill 的采集脚本（`compose_report.py` 或 `compose_fusion_report.py`，以脚本速查为准）在正常生成和 `--dry-run` 时都于写盘前标记 `data_source.semantic_review.status=pending`，产出 `output/draft.json` 与 `output/draft.html`/`draft.md`。后两者只是预览，不能交付；`apply_content_review`、`organize_report` 等确定性整理不等于实际 AI 审校。
2. **实际阅读再判断**：当前 AI 智能体打开 draft，逐项阅读 `subject`、`core_analysis`、`metrics`、`caliber`、`analysis_request`、`data_source`，按含义做标准化归类、3–5 句三层摘要和有证据的洞察；只引用本报告实际存在的 JSON Pointer，数字逐字取自所引 values，保留否定、最高/至少/至多、试用期/转正后、仅限/部分、疑似/待定/已失效等限定；无数据不生成事实或业务判断。
3. **准备审校请求**：`python scripts/review_report.py --input output/draft.json --request output/review-request.json`。该命令只读草稿，不调用 MCP、外部模型 API，也不新增查询。
4. **写回实际判断**：按请求的 `response_fields` 将逐句摘要、标准化和含 evidence 的洞察写入 `output/ai-review.json`；`source_sha256` 必须与请求一致。字段与 JSON Pointer 规则见 `references/report-output.md`。
5. **应用并核对成品**：`python scripts/review_report.py --input output/draft.json --review output/ai-review.json --output output/final/report.json --report-output output/final/report.html`；核对最终 JSON、HTML、Markdown（目录、图表、空章节）后才交付。不得停在审校请求文件，也不得另存手工润色件冒充最终报告。
6. **展示纪律**：空板块连标题和目录一起隐藏；真实 `0`/`False` 原样保留；失败或未查询只在口径限制中简述，不补 0、不推断“无风险”或“无数据”。空维度只影响展示，不从 `quality_report` 分母抹去未覆盖维度；AI 标准化/摘要是解释视图，不新增数据来源或源数据覆盖率。

- **渲染前置检查**：执行会产出含图表 HTML / PDF 的报告命令前，先验证 `node --version` 与本 skill 自带 `assets/vendor/echarts.min.js` 存在；内嵌静态 SVG 的生成需要 Node.js（推荐当前 LTS，无需 npm 包），缺失时报告生成明确报错。查看已生成的 HTML 与 Markdown 输出不需要 Node。

## 脚本速查
以下采集示例只生成待审校草稿（`data_source.semantic_review.status=pending`）；最终报告须按上方门禁用 `review_report.py` 生成。

```bash
# 校验连接配置（脱敏）
python scripts/validate_config.py --allow-placeholders

# 连通性自测
python scripts/mcp_client.py ping
python scripts/mcp_client.py list-tools

# 干跑（不调真实 API，用样例数据组装报告骨架）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output output/channel.json \
  --report-output output/channel.html

# 企业渠道分析模式（真实查询）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --output output/channel.json \
  --report-output output/channel.html

# 渠道检索模式：按关键词 + 地址
python scripts/compose_report.py \
  --search "半导体" \
  --address "深圳" \
  --output output/channel_search.json \
  --report-output output/channel_search.html

# 明确授权扩大渠道搜索明细预算（先按 total 估算页数，确认必要后提高）
python scripts/compose_report.py \
  --search "半导体" \
  --max-pages 3 \
  --output output/channel_search.json

# 手动调单个工具
python scripts/mcp_client.py call-tool \
  --tool channel_insight_channel_analysis \
  --arguments-json '{"matchKeyword": "示例科技有限公司", "keywordType": "name"}'

# 重渲染已有 JSON
python scripts/render_report.py --input output/channel.json --output output/channel.html
python scripts/render_report.py --input output/channel.json --output output/channel.md
```

## 输出字段

- `subject`：企业全称、匹配关键词、主体类型、是否自动补全、是否渠道检索模式。
- `abstract` / `summary`：封面摘要与详细摘要。
- `metrics`：渠道总数、同行平均渠道数、渠道数量同行排名、供应商总数、覆盖区域数、渠道/供应商命中数等指标卡；注册资本/营收只展示上游序位排名与区间，方向未说明。
- `caliber`：匹配对象、匹配方式（含模式标注）、数据范围、产品、局限。
- `core_analysis`：渠道分析（KV）、渠道搜索明细（表）。
- `representative_records`：代表性渠道/供应商记录。
- `insights`：结构化解读（渠道规模 / 同行排名 / 渠道结构 / 渠道检索规模）。
- `data_source`：MCP server、数据产品、生成时间、是否 dry-run、模式（enterprise / channel_search）、渠道搜索分页披露（`pagination`）与调用复用统计（`call_usage`）。

<!-- DOMAIN_DELIVERABLES_SKILL_DOC -->
### 领域原生高价值交付物（Deliverables）

当传入 `--output` 或 `--report-output` 时，采集草稿与 `review_report.py` 终稿会在同目录自动生成下列领域原生交付物（写入 `payload["deliverables"]`）：

- `渠道生态与上下游网络台账_<主体>.xlsx`（``xlsx``）：4-Sheet 渠道台账（渠道同行位置总览 / 下游客户生态名录 / 上游供应商生态名录 / 渠道搜索候选池）
- `供应链上下游关系交互图谱_<主体>.html`（``graph_html``）：纯离线双翼星型 `<svg>` 上下游关系交互图谱与客商名录筛选看板，零外部 CDN

- **控制参数**：`--no-deliverables` 可跳过上述扩展交付物生成；`--basic-only` 可关闭扩展 MCP 探测调用（当前已兼容新增工具：`channel_insight_business_relation_graph`、`channel_insight_enterprise_customers`、`channel_insight_enterprise_suppliers`）。
- **反幻觉边界**：下游客户与上游供应商严格分表，标注账期/金额字段缺口，不将公开往来名录推断为独家供货关系。

若 API 调用失败，明确报出缺失的配置 / 缺失的工具 / MCP 错误 / 参数校验错误 / 上游网络错误，给出 dry-run 命令或配置步骤，绝不暴露密钥。
