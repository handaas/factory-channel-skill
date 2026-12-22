# factory-channel-skill：业务场景示例交付物

本目录与 [README.md](../README.md)、[PRODUCT_README.md](../PRODUCT_README.md) 中的业务场景一一对应，提供可直接打开查阅的最新完整交付物组合。

| 场景标题 | 模式 | 示例对象 | 快速查看交付物 |
| --- | --- | --- | --- |
| [深圳迈瑞生物医疗电子股份有限公司 供应链深度审计与客商风控报告](channel_audit_mindray/README.md) | `supply_audit` | 深圳迈瑞生物医疗电子股份有限公司 | [Word](channel_audit_mindray/供应链深度审计与风控专报_深圳迈瑞生物医疗电子股份有限公司.docx) · [Excel](channel_audit_mindray/供应链深度审计与客商风控台账_深圳迈瑞生物医疗电子股份有限公司.xlsx) · [JSON](channel_audit_mindray/data.json) |
| [比亚迪股份有限公司 企业规模同行基准报告](channel_byd/README.md) | `enterprise` | 比亚迪股份有限公司 | [HTML](channel_byd/供应链上下游关系交互图谱_比亚迪股份有限公司.html) · [Word](channel_byd/供应链上下游与渠道分析专报_比亚迪股份有限公司.docx) · [JSON](channel_byd/data.json) |
| [迈瑞 vs 联影 竞品供应链与渠道对标报告](channel_compare_mindray_uih/README.md) | `compare` | 迈瑞 vs 联影 | [HTML](channel_compare_mindray_uih/竞品供应链与渠道对标看板_迈瑞_vs_联影.html) · [Word](channel_compare_mindray_uih/竞品供应链与渠道对标专报_迈瑞_vs_联影.docx) · [JSON](channel_compare_mindray_uih/data.json) |
| [光伏逆变器 渠道寻源与经销商筛选报告](channel_search_pv_inverter/README.md) | `search` | 光伏逆变器 | [Word](channel_search_pv_inverter/渠道寻源与经销商尽调专报_光伏逆变器.docx) · [Excel](channel_search_pv_inverter/渠道寻源与经销商评分台账_光伏逆变器.xlsx) · [JSON](channel_search_pv_inverter/data.json) |

## 说明与归档

- 场景元数据清单：[scenarios.json](scenarios.json)
- 以上示例均由实测数据按当前规范离线复编而成；各项指标口径、样本边界及局限详见各场景子目录 `README.md` 与报告文末「口径与边界」。
- 早期历史验收批次（2026-10-27）原始记录保留在本地 `test-records/live-replaced-20261027/`（仅本地审计留档，不随远端仓库发布）。
- 若场景包含 HTML 交互看板/报告，支持在浏览器中直接打开、离线交互筛选以及通过打印功能导出 PDF。
