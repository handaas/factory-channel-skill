---
name: factory-channel-skill
description: >-
  基于公开渠道名录、招投标合作记录、企业经营关系图谱与工商司法数据的企业上下游供应链、渠道寻源与竞品对标分析工具。
  支持四大业务场景：单企上下游关系图谱（enterprise）、渠道寻源与 Top 候选经销商深度尽调评分（--mode search）、供应链合作粘性深度审计与客商风控（--mode supply_audit）、多企业竞品供应链与重合客群横向对标（--compare）。
  内置当前存续/近12个月 vs 12个月前历史司法风险双轨分层、双角色客商同体预警及直客/招采代理自动区分；按业务场景精准输出最终交付物：单企图谱与竞品对标输出离线交互 HTML 看板 + 可编辑 Word 专报 + data.json，供应链深度审计与渠道寻源输出可编辑 Word 专报 + 多工作表 Excel 台账 + data.json。
  触发词：上下游关系、供应商查询、大客户名单、渠道寻源、经销商筛选、供应链深度审计、竞品供应链对标、重合客户排查、关联交易核查、工厂渠道。
---

# 上下游供应链与渠道关系查询（factory-channel-skill）

基于企业公开披露的上下游合作记录、经营关系图谱、渠道检索名录及工商/股权/涉诉核查数据，支撑单企生态摸底、经销商寻源准入、供应链深度审计及多竞品渠道横向对标。

## 1. 四大核心业务场景

| 场景模式 | 参数入口 | 核心分析与输出价值 |
| --- | --- | --- |
| **企业上下游图谱（默认 `enterprise`）** | `--enterprise "<企业全称>"` | 多页全量拉取上下游客户/供应商，绘制双翼关系图谱与统计图，检测客商同体预警、隐性股权/高管关联及目标与客商双轨司法风险。 |
| **渠道寻源与经销商筛选（`search`）** | `--mode search --search "<关键词>"` | 多页采样渠道候选池统计地域/资本/年限/产品标签分布，对 Top 8 候选商联合工商、同行规模与当前/历史双轨涉诉风险输出 0–100 分准入短名单。 |
| **供应链深度审计（`supply_audit`）** | `--mode supply_audit --enterprise "<企业全称>"` | 多页下游客户 + 全量上游供应商 + 经营关系图谱，分析复购粘性（`cooperationTimes`）、直客 vs 招采代理机构结构、全国省市覆盖及 Top 8 客商双轨风控。 |
| **竞品供应链横向对标（`compare`）** | `--compare "<企业A>,<企业B>"` | 按企业和上下游方向分列已扫描条数、公开总量与清洗后主体数。基于可核对的记录列示重合客户、共同供应商与仅在一方样本可见的重复合作客户。逐项说明分页是否完整及展示条数。 |

## 2. 常用命令示例

```bash
# 1. 企业上下游关系图谱与客商关联风控（HTML看板 + Word + data.json）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 6 --page-size 20 \
  --output-dir <输出目录> \
  --build

# 2. 渠道寻源与八家候选经销商核查（Word + Excel + data.json）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --mode search --search "光伏逆变器" \
  --max-pages 6 --page-size 20 --audit-top 8 \
  --output-dir <输出目录> \
  --build

# 3. 供应链深度审计（Word + Excel + data.json）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --mode supply_audit --enterprise "深圳迈瑞生物医疗电子股份有限公司" \
  --max-pages 6 --page-size 50 --probe-top 8 \
  --output-dir <输出目录> \
  --build

# 4. 多企业竞品供应链与重合客群横向对标（HTML看板 + Word + data.json）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --compare "深圳迈瑞生物医疗电子股份有限公司,上海联影医疗科技股份有限公司" \
  --max-pages 6 --page-size 50 \
  --output-dir <输出目录> \
  --build

# 5. 离线样例验通（不消耗接口额度，支持全部 4 种模式）
python3 <SKILL_DIR>/scripts/collect_data.py \
  --enterprise "示例科技有限公司" --dry-run --output-dir <输出目录> --build
```

已有 `data.json` 时可单独重编译与执行质量检查：

```bash
python3 <SKILL_DIR>/scripts/build_deliverables.py --input <输出目录>/data.json --output-dir <输出目录>
python3 <SKILL_DIR>/scripts/verify_gate.py <输出目录>
```

可选控制参数：`--basic-only`（仅查基础同行规模）、`--no-deep-probe`（关闭客商关联/风险核查）、`--probe-top N`（控制核查客商数）、`--audit-top N`（寻源模式深度尽调家数）。

## 3. 分场景交付物矩阵（V3 规范）

**Word 版式**随业务场景确定。供应链风险采用工业厂区，上下游交易关系、渠道结构比较采用网络节点，经销商寻访采用地形等高线。同一场景沿用对应的构图和配色。A4 封面文字用可编辑段落排版，禁用表格和文本框。正文表格不设可见边框，保留业务图表、数据来源和统计口径。按 `requirements.txt` 安装依赖，Pillow 用于绘制封面插图。使用 `scripts/build_deliverables.py` 生成，并由 `scripts/verify_gate.py` 校验。

**HTML 阅读顺序**　单家企业从客户、供应商和重复合作记录展开，同一企业兼具采购与供应身份时单列。渠道比较按共同客户、共同供应商与地区分布展开。只有一方样本可见的往来记录保留样本说明，避免写成独家合作。

通过 `build_deliverables.py` 生成网页。首段和关键数字取自本次数据，缺失项省略，零值保留。验收时检查窄屏排版、页内链接、关闭脚本时的静态图及 A4 打印效果。

按业务场景精准交付确认在役格式，已退场历史格式不再生成并在编译阶段自动清理：

| 场景模式 | 交互式 HTML 看板 | 可编辑 Word 专报（含 2x 高清图表） | 多工作表 Excel 台账 | 结构化数据包 |
| --- | --- | --- | --- | --- |
| **企业上下游图谱（`enterprise`）** | `供应链上下游关系交互图谱_<主体>.html` | `供应链上下游与渠道分析专报_<主体>.docx` | — | `data.json` |
| **竞品供应链对标（`compare`）** | `竞品供应链与渠道对标看板_<主体>.html` | `竞品供应链与渠道对标专报_<主体>.docx` | — | `data.json` |
| **供应链深度审计（`supply_audit`）** | — | `供应链深度审计与风控专报_<主体>.docx` | `供应链深度审计与客商风控台账_<主体>.xlsx`（5 表） | `data.json` |
| **渠道寻源与筛选（`search`）** | — | `渠道寻源与经销商尽调专报_<关键词>.docx` | `渠道寻源与经销商评分台账_<关键词>.xlsx`（4 表） | `data.json` |

- **交互 HTML 看板（仅 `enterprise` / `compare`）**：离线自包含，内嵌静态 SVG 图表与双翼拓扑图、报告开头的「数据洞察」、筛选与折叠展开、CSV 导出、原生 A4 打印排版及文末直展两个附录（`附录一：口径与边界` + `附录二：指标口径与专业术语注释`）。
- **V3 Word 报告（全 4 种模式）**：配备**A4 独立封面**（首页隐藏页眉、页脚）、**正文使用微软雅黑**、**报告开头的「数据洞察」**、2x 高清嵌入式图表（无 HTML 模式下纯内存栅格化）、双轨风险表、核心明细表及**文末附录**（`附录一：口径与边界` + `附录二：指标口径与专业术语注释`）。
- **Excel 台账（仅 `supply_audit` / `search`）**：4–5 工作表结构化业务台账，支持筛选、排序与跟进管理。
- **交付检查（`verify_gate.py`）**：按场景检查文件白名单、独立封面、全包字体锁定、顶部洞察、文末附录、高清图表、跨文件一致与防泄露，并对 `enterprise` / `compare` 含 HTML 看板的场景同步执行 `node --check` JS 语法校验。

**Excel 阅读重点**　供应链核查先看合作和司法记录，寻源先看候选经销商及筛选依据。详见 [Excel 阅读重点及格式](references/deliverable-spec.md#excel-阅读重点及格式)。

## 4. 数据口径与风控纪律

- **风险时效双轨分层**：所有司法风险画像均按近 12 个月及当前存续态（失信、限高、在列异常、近期被执行/开庭/公告）与 12 个月前历史已结记录严格分列，避免陈旧历史案件掩盖当前真实履约状态。
- **噪声清洗与代理区分**：采集建模阶段自动过滤误混入的电话号码/纯数字噪声与重复别名；供应链审计与竞品对标中自动标注招采代理与贸易机构，便于区分真实终端直客。
- **公开披露与空值约定**：结果仅覆盖公开可查记录，不推定未公开商业合同；`-` 表示未披露，`0` 表示确认为零。

## 5. 运行依赖与配置说明

- **运行环境**：Python 3.10+、Node.js（使用本目录离线 `assets/vendor/echarts.min.js` 预渲染静态 SVG）、Playwright + Chromium（Word 高清图表栅格化）。执行 `pip install -r factory-channel-skill/requirements.txt` 安装依赖。
- **服务配置**：远程模式配置专属环境变量 `FACTORY_CHANNEL_MCP_URL` 与 `FACTORY_CHANNEL_MCP_TOKEN`；未配置时自动连接本地 `handaas-mcp-server/factory-channel-mcp-server/server/mcp_server.py`，严格单服务闭环。
- **凭证安全**：令牌仅通过受控环境变量注入，切勿提交到仓库、写入 URL 或打印到日志中。

详见 [交付物规范](references/deliverable-spec.md) 与 [接口参考](references/mcp-tools-reference.md)。

## 无数据早退约定

- 若实时查询在当前业务维度全库 0 命中（含主体未匹配或双主体对比中任一方无数据），脚本将**直接终止报告生成**（不产出空壳 HTML/Excel/Word），输出结构化 `status="no_data"` 提示并以退出码 `2` 结束。
- 遇到退出码 `2` 时，请直接向用户说明无法分析的原因与排查建议（核对工商全称、切换核心运营子公司或放宽检索条件），严禁编造数据或强行生成空报告。

## 报告写法

Excel 的关键指标列在总览页。把筛选条件、符合条件的企业数和实际核查数分开写。说明推荐联系的具体依据，分别列出客户、供应商及兼有两种身份的企业。

比较合作企业、地区和记录次数。只在一方样本中出现的客户称为单方样本客户，独家代理关系需查合同。

标题直接写所查事项。正文先列事实与统计范围，再写判断或待核实的材料。保留原始名称和披露精度，避免用颜色代替具体建议。
