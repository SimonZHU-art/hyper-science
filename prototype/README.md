# Hyper Science 技术验证原型

版本0.1.0-technical，2026-11-16。入口是本地CLI，由可信本机操作者使用。输入结构化机制样例，执行形式检查，输出带来源引用、状态、用量及输入hash的报告；支持持久化、重试、中断恢复、取消、导出、重新计算和备份恢复。输出始终`auto_execute:false`。

这不是面向专业用户的完整prototype：文献检索/解析、真实模型生成、浏览器交互、隔离求解器和生产身份系统仍按PRD实施。当前没有模型调用，没有把预录输出当作在线模型回答。

## 使用

在项目根目录运行，先按`verification/requirements-lock.txt`安装依赖。示例数据库使用新目录，避免覆盖研究数据。

```powershell
.venv-prd\Scripts\python.exe -m prototype.cli --db .prototype\demo.db grant demo
.venv-prd\Scripts\python.exe -m prototype.cli --db .prototype\demo.db run fixtures\transfer\F02.json --asset demo --key first
.venv-prd\Scripts\python.exe -m pytest verification\test_contracts.py prototype\test_workflow.py -q
```

`show JOB_ID`查看，`export JOB_ID 新文件.json`导出。使用`recover`前必须停止所有worker；本版本仅支持单机排他恢复，不支持分布式租约。`grant`是可信本机管理员能力，不能直接暴露成无鉴权HTTP接口。

`python -m prototype.probe --out 新目录 --label 自定义标签`运行组合验收，输出数据库、研究包、任务账本和receipt.json；已存在目录会拒绝覆盖。Windows与Ubuntu环境的记录保存在`evidence/technical-v03-windows`和`evidence/technical-v03-linux`。两者由同一Agent编写、执行，独立性限于操作系统、解释器、数据库与输入试次，不是独立专业评审。

## 开源与自研边界

| 能力 | 采用 | 本项目实现 |
| --- | --- | --- |
| 输入契约 | jsonschema | 机制对象字段、错误/未知终态 |
| 单位与图对应 | Pint、NetworkX | DN规则与来源/前提引用 |
| 授权 | Apache Casbin | 持久化授权、epoch与任务归属 |
| 持久化与备份 | Python sqlite3 / SQLite | 事务化任务、尝试与审计事件 |
| 验收 | pytest、SciPy现有统计检查 | 故障场景、组合验收与漏记检测 |
| 可恢复任务 | SQLite事务能力 | 小型显式状态机；未来分布式任务再接LangGraph/持久化checkpointer |

本轮没有复制Light Science、PaperQA或SciAgents的代码。LangGraph适合后续模型节点/人工等待和持久化编排；当前仅一个确定性本地节点，引入服务与迁移成本暂不合算。生产仍采用原选型中的Postgres、对象存储、身份服务，不把本机DB试验替代生产验证。

SQLite事务和在线备份分别按[官方事务说明](https://www.sqlite.org/lang_transaction.html)与[Python 3.11备份接口](https://docs.python.org/3.11/library/sqlite3.html#sqlite3.Connection.backup)实现。许可依据[SQLite官方说明](https://www.sqlite.org/copyright.html)及本地发行包许可文件；完整记录见`evidence/technical-v03-rights.json`。

## 结果与计量

`completed`只代表工程节点结束，科学状态另在`judgment_status`；正形式样例是`needs_review`，反例`does_not_meet`，缺前提`needs_evidence`。报告不能证明新迁移成立。

失败、重试与中断都有独立attempt；中断丢失的运行时长保留unknown计数。tokens和API现金为0仅因连接器没有外部模型调用；本地设备、作者工程时间和人工研究成本未知，不能据此宣称科研免费。故障注入检验状态处理，不是实测网络超时或电源故障。

导出不携带权限，导入须新授权并重新计算。备份包含完整本机DB及权限，只能作为可信同一环境恢复，不能当作跨组织分享包。当前hash用于检出意外修改，不是防有权限攻击者篡改的签名系统。撤销不能收回此前已导出的副本。
