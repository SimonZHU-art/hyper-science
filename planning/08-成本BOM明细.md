# Hyper Science 成本BOM明细

## 本版实施顺序

先技术补证与prototype，再由专业用户使用并反馈。T0技术原型已执行；M1不再以前置人工服务/真题采用为启动条件。M0原10题专业验证后移至M1之后，M2—M4仍须各自实证。完整变更与技术边界见[技术补证与prototype优先](09-技术先行与专业试用.md)。

版本：plan-0.3.0-draft。唯一源planning/bom.json；价格为含税外采等价假设，非报价或已批准额度。

| 行ID / 阶段 / 里程碑 | 类别与单位 | 数量low/base/high | 单位资源low/base/high |
| --- | --- | --- | --- |
| M0-TRIAL-INF / validation / M0 | inference；完整研究迁移包（已含单包失败/重试假设） | 30/30/30 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M0-POC-INF / validation / M0 | inference；完整研究迁移包（已含单包失败/重试假设） | 10/10/10 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M0-INFRA / validation / M0 | infrastructure；实例月（一次性里程碑窗口） | 0.5/0.5/0.5 | cash:500/1000/2000 |
| M0-TOOLS / validation / M0 | tool_licenses；阶段工具/资料获取预留 | 1/1/1 | cash:0/200/1000 |
| M0-BUILD / validation / M0 | human_delivery；阶段该类人工投入 | 1/1/1 | cash:15000.0/28125.0/45000.0；owner_hours:4/6/8；team_hours:120.0/150.0/180.0 |
| M0-QA / validation / M0 | support_rework；阶段该类人工投入 | 1/1/1 | cash:3000.0/5625.0/9000.0；team_hours:24.0/30.0/36.0 |
| M0-COORD / validation / M0 | acquisition；阶段该类人工投入 | 1/1/1 | cash:1200.0/2250.0/3600.0；team_hours:9.6/12.0/14.4；relationship_uses:5/7/10 |
| M0-EXPORT / validation / M0 | shutdown_migration；阶段该类人工投入 | 1/1/1 | cash:800.0/1500.0/2400.0；team_hours:6.4/8.0/9.6 |
| M0-EQUIP / validation / M0 | materials_equipment；共享开发设备摊销月 | 1.0/1.0/1.0 | cash:0/100/300 |
| M0-PAY / validation / M0 | tax_payment；阶段支付/交易附加预留 | 1/1/1 | cash:0/100/500 |
| M1-SMOKE-INF / development / M1 | inference；完整研究迁移包（已含单包失败/重试假设） | 20/20/20 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M1-REWORK-INF / development / M1 | inference；完整研究迁移包（已含单包失败/重试假设） | 10/10/10 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M1-INFRA / development / M1 | infrastructure；实例月（一次性里程碑窗口） | 0.75/0.875/1 | cash:500/1000/2000 |
| M1-TOOLS / development / M1 | tool_licenses；阶段工具/资料获取预留 | 1/1/1 | cash:0/200/1000 |
| M1-BUILD / development / M1 | human_delivery；阶段该类人工投入 | 1/1/1 | cash:26250.0/47812.5/75000.0；owner_hours:4/8/12；team_hours:210.0/255.0/300.0 |
| M1-QA / development / M1 | support_rework；阶段该类人工投入 | 1/1/1 | cash:5250.0/9562.5/15000.0；team_hours:42.0/51.0/60.0 |
| M1-COORD / development / M1 | acquisition；阶段该类人工投入 | 1/1/1 | cash:2100.0/3825.0/6000.0；team_hours:16.8/20.4/24.0；relationship_uses:2/4/8 |
| M1-EXPORT / development / M1 | shutdown_migration；阶段该类人工投入 | 1/1/1 | cash:1400.0/2550.0/4000.0；team_hours:11.2/13.6/16.0 |
| M1-EQUIP / development / M1 | materials_equipment；共享开发设备摊销月 | 1.5/1.75/2.0 | cash:0/100/300 |
| M1-PAY / development / M1 | tax_payment；阶段支付/交易附加预留 | 1/1/1 | cash:0/100/500 |
| M2-TRIAL-INF / development / M2 | inference；完整研究迁移包（已含单包失败/重试假设） | 180/180/180 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M2-ABLATION-INF / development / M2 | inference；完整研究迁移包（已含单包失败/重试假设） | 30/30/30 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M2-REGRESSION-INF / development / M2 | inference；完整研究迁移包（已含单包失败/重试假设） | 20/20/20 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M2-INFRA / development / M2 | infrastructure；实例月（一次性里程碑窗口） | 1/1.25/1.5 | cash:500/1000/2000 |
| M2-TOOLS / development / M2 | tool_licenses；阶段工具/资料获取预留 | 1/1/1 | cash:0/200/1000 |
| M2-BUILD / development / M2 | human_delivery；阶段该类人工投入 | 1/1/1 | cash:37500.0/73125.0/120000.0；owner_hours:4/8/12；team_hours:300.0/390.0/480.0 |
| M2-QA / development / M2 | support_rework；阶段该类人工投入 | 1/1/1 | cash:7500.0/14625.0/24000.0；team_hours:60.0/78.0/96.0 |
| M2-COORD / development / M2 | acquisition；阶段该类人工投入 | 1/1/1 | cash:3000.0/5850.0/9600.0；team_hours:24.0/31.2/38.4；relationship_uses:2/4/8 |
| M2-EXPORT / development / M2 | shutdown_migration；阶段该类人工投入 | 1/1/1 | cash:2000.0/3900.0/6400.0；team_hours:16.0/20.8/25.6 |
| M2-EQUIP / development / M2 | materials_equipment；共享开发设备摊销月 | 2.0/2.5/3.0 | cash:0/100/300 |
| M2-PAY / development / M2 | tax_payment；阶段支付/交易附加预留 | 1/1/1 | cash:0/100/500 |
| M3-COLLAB-INF / development / M3 | inference；完整研究迁移包（已含单包失败/重试假设） | 60/60/60 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M3-REWORK-INF / development / M3 | inference；完整研究迁移包（已含单包失败/重试假设） | 10/10/10 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M3-INFRA / development / M3 | infrastructure；实例月（一次性里程碑窗口） | 1.5/1.75/2 | cash:500/1000/2000 |
| M3-TOOLS / development / M3 | tool_licenses；阶段工具/资料获取预留 | 1/1/1 | cash:0/200/1000 |
| M3-BUILD / development / M3 | human_delivery；阶段该类人工投入 | 1/1/1 | cash:56250.0/109687.5/180000.0；owner_hours:4/8/12；team_hours:450.0/585.0/720.0 |
| M3-QA / development / M3 | support_rework；阶段该类人工投入 | 1/1/1 | cash:11250.0/21937.5/36000.0；team_hours:90.0/117.0/144.0 |
| M3-COORD / development / M3 | acquisition；阶段该类人工投入 | 1/1/1 | cash:4500.0/8775.0/14400.0；team_hours:36.0/46.8/57.6；relationship_uses:2/4/8 |
| M3-EXPORT / development / M3 | shutdown_migration；阶段该类人工投入 | 1/1/1 | cash:3000.0/5850.0/9600.0；team_hours:24.0/31.2/38.4 |
| M3-EQUIP / development / M3 | materials_equipment；共享开发设备摊销月 | 3.0/3.5/4.0 | cash:0/100/300 |
| M3-PAY / development / M3 | tax_payment；阶段支付/交易附加预留 | 1/1/1 | cash:0/100/500 |
| M4-TARGET-INF / development / M4 | inference；完整研究迁移包（已含单包失败/重试假设） | 80/80/80 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M4-REWORK-INF / development / M4 | inference；完整研究迁移包（已含单包失败/重试假设） | 20/20/20 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| M4-INFRA / development / M4 | infrastructure；实例月（一次性里程碑窗口） | 2/2.5/3 | cash:500/1000/2000 |
| M4-TOOLS / development / M4 | tool_licenses；阶段工具/资料获取预留 | 1/1/1 | cash:0/200/1000 |
| M4-BUILD / development / M4 | human_delivery；阶段该类人工投入 | 1/1/1 | cash:75000.0/157500.0/270000.0；owner_hours:4/8/12；team_hours:600.0/840.0/1080.0 |
| M4-QA / development / M4 | support_rework；阶段该类人工投入 | 1/1/1 | cash:15000.0/31500.0/54000.0；team_hours:120.0/168.0/216.0 |
| M4-COORD / development / M4 | acquisition；阶段该类人工投入 | 1/1/1 | cash:6000.0/12600.0/21600.0；team_hours:48.0/67.2/86.4；relationship_uses:2/4/8 |
| M4-EXPORT / development / M4 | shutdown_migration；阶段该类人工投入 | 1/1/1 | cash:4000.0/8400.0/14400.0；team_hours:32.0/44.8/57.6 |
| M4-EQUIP / development / M4 | materials_equipment；共享开发设备摊销月 | 4.0/5.0/6.0 | cash:0/100/300 |
| M4-PAY / development / M4 | tax_payment；阶段支付/交易附加预留 | 1/1/1 | cash:0/100/500 |
| O-RESEARCH-INF / operation / None | inference；每运营月完整研究包 | 30/100/300 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| O-CURATION-INF / operation / None | inference；每运营月完整研究包 | 10/20/40 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| O-INFRA / operation / None | infrastructure；每运营月实例 | 1/1/1 | cash:500/1000/2000 |
| O-TOOLS / operation / None | tool_licenses；每运营月工具/合法资料 | 1/1/1 | cash:0/200/1000 |
| O-EDIT / operation / None | human_delivery；每运营月该类人工 | 1/1/1 | cash:1500.0/4500.0/9000.0；team_hours:12/24/36 |
| O-SUPPORT / operation / None | support_rework；每运营月该类人工 | 1/1/1 | cash:500.0/1500.0/3000.0；team_hours:4/8/12 |
| O-COORD / operation / None | acquisition；每运营月该类人工 | 1/1/1 | cash:250.0/750.0/1500.0；team_hours:2/4/6；relationship_uses:1/2/4 |
| O-DRILL / operation / None | shutdown_migration；每运营月该类人工 | 1/1/1 | cash:250.0/750.0/1500.0；team_hours:2/4/6 |
| O-EQUIP / operation / None | materials_equipment；每运营月设备折算 | 1/1/1 | cash:0/100/300 |
| O-PAY / operation / None | tax_payment；每运营月支付附加预留 | 1/1/1 | cash:0/100/500 |
| X-INF / exit / None | inference；退出转换任务 | 2/5/10 | cash:1.84/5.2/14.8；tokens:68000/200000/560000 |
| X-INFRA / exit / None | infrastructure；退出存储保留月 | 0.25/0.5/1 | cash:500/1000/2000 |
| X-TOOLS / exit / None | tool_licenses；退出工具 | 1/1/1 | cash:0/100/500 |
| X-HUMAN_DELIVERY / exit / None | human_delivery；退出不适用投入 | 1/1/1 | 当前计算情景不发生；见源数据原因 |
| X-REWORK / exit / None | support_rework；退出返工 | 1/1/1 | cash:0.0/1500.0/6000.0；team_hours:0/8/24 |
| X-NOTICE / exit / None | acquisition；退出对接 | 1/1/1 | cash:125.0/375.0/1000.0；team_hours:1/2/4；relationship_uses:1/2/4 |
| X-MATERIALS_EQUIPMENT / exit / None | materials_equipment；退出不适用投入 | 1/1/1 | 当前计算情景不发生；见源数据原因 |
| X-PAY / exit / None | tax_payment；退出支付附加预留 | 1/1/1 | cash:0/100/500 |
| X-MIGRATE / exit / None | shutdown_migration；退出迁移/交接人工 | 1/1/1 | cash:2000.0/7500.0/20000.0；owner_hours:2/4/8；team_hours:16/40/80 |

所有行来源、责任岗位和零值理由见[bom.json](bom.json)。团队工时按阶段核总，输入/输出/重试计量按真实运行更新；推理现金与token不重复折算。
