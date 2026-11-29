# PRD参考检查器

本目录是plan-0.2.0-draft的设计检查资产，不是Hyper Science产品。复用jsonschema、Pint、NetworkX、SciPy、Apache Casbin和pytest；依赖只装在项目.venv-prd，锁定版本见requirements-lock.txt。

在项目根目录建立隔离环境并安装锁后运行：

```powershell
uv venv .venv-prd --python 3.11 --no-python-downloads
uv pip install --python .venv-prd/Scripts/python.exe -r verification/requirements-lock.txt
.venv-prd/Scripts/python.exe -m pytest verification/test_contracts.py -q --junitxml=evidence/prd-v02-contract-tests.xml
.venv-prd/Scripts/python.exe tools/collect_prd_checks.py
```

核心模块：transfer.py、evaluation.py、access.py、bom.py。检查覆盖六个冻结门槛样例、旧聚合指标反例、正向/未知场景、重复样本、天花板、跨组织访问、块间撤销、队列/在途顺序、授权库失效及成本重复/阶段归属。

形式met仍为needs_review；合约输入均为构造，专业/真人/现实评议没有发生。Casbin+SQLite原型验证该有序状态契约，生产PostgreSQL、多worker、HTTP/对象存储缓冲和真实模型外发在对应阶段集成测试。
