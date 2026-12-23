# 数据来源与处理

## 可随代码直接复算的材料

- [业务目录](../src/accessrisk/enterprise_catalog.py)、[员工与角色](../src/accessrisk/enterprise_fixture.py)、[批量输入生成器](../src/accessrisk/governance_intake.py)及[三组 CSV](../examples/access-review)均使用合成业务数据。人物、工单、组织和字段值是实验构造。
- [行为回放](../scripts/synthetic_replay.py)用固定种子生成登录和拷贝事件、测试标注和临时 Parquet 文件。程序退出时清理临时目录。
- [受控审计输入](../results/pilot-v3)来自隔离的 PostgreSQL、pgAudit 与 Keycloak 实验。使用合成身份、表和动作，保留复核需要的实验标识、时间、引用、覆盖水位和受控标签。页面使用精简投影，原始数据库表、运行数据库和登录凭据均未附带。
- [选源对照](../results/routing-comparison-v1)保留构造题、查询顺序与后端验证结果。程序可以重放两轮选择，复核同一裁决器的输出。模型权重和推理服务不在仓库中。

## 外部研究数据

页面只含以下外部数据的统计汇总。各数据集独立分析，不跨来源关联账号。代码的 MIT 许可不改变数据发布方的条款。若要从原始文件重新计算，请从发布方取得相应版本，遵守其使用条件，在本机按表中路径放置。常规测试、静态浏览和合成研究均不需要这些文件。

| 数据与署名 | 本机相对路径 | 用途与输出 |
| --- | --- | --- |
| [Amazon Employee Access，OpenML 4135 v1](https://www.openml.org/api/v1/json/data/4135)，源自 [Amazon Employee Access Challenge](https://www.kaggle.com/c/amazon-employee-access-challenge/data) | `data/openml-4135/Amazon_employee_access.arff` | 对 32,769 条历史申请做按行、主管、资源三种切分。另对经理与资源同时留出，固定测试格与训练量，比较[复核队列](../research/review_transfer/)和[统一排队](../research/review_transfer/pooling/)。只输出各预算的队列命中数、同分边界和覆盖计数。[固定实验方案](APPROVAL_PROTOCOL.md) |
| Ken Montanez，2011，[Amazon Access Samples，UCI 216](https://doi.org/10.24432/C5JW2K)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | `data/amazon-access-uci/amazon-access-216.zip` | 在 36,063 行权限快照上排除本人并按组投票，比较预测组与历史组。只保留聚合计数和置换对照。[方法](PUBLIC_ENTITLEMENTS.md) |
| V. J. Mayor Gallego、R. M. Estepa Alonso、A. J. Estepa Alonso、J. E. Diaz-Verdejo，2026，[IAM-UEBA v1](https://zenodo.org/records/22871318)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | `data/iam-ueba-v1/events.csv` | 在 2,184,272 条事件中提取直接授权变更，在变更附近插入假想读取，输出时点判定与缺证统计。无真实查询结果，不尝试识别个人。[方法](IAM_REPLAY.md) |
| Los Alamos National Laboratory，[User-Computer Authentication Associations in Time](https://csr.lanl.gov/data/auth/)，[DOI](https://doi.org/10.11578/1160076) | `data/lanl-auth/lanl-auth-dataset-1-00.bz2` | 使用第一个分片的 67,054,840 条成功认证事件，对比固定和滚动七天基线。发布每日与分段汇总，不输出用户、主机或关系名单。[方法](LANL_REVIEW_STABILITY.md) |

公开页面可访问不代表允许再分发原文件。仓库不含上表原文件、行级投影、全量索引或竞赛提交文件。

### 输入文件的 SHA-256

| 输入 | 文件摘要 |
| --- | --- |
| OpenML 4135 | `4f33c09f3612b5de1294ca664eec7fd1bb56a94b05d0352219794a37e4acc8cc` |
| UCI 216 | `d493e3378508b7f3141253c421c2267923fd8ca60ea4088afe72b21b8228d224` |
| IAM-UEBA v1 | `946d31b5398f9e48d217614c012e97205c3924def62cf93d82a69796c2162576` |
| LANL 认证分片 | `c8e5efe0b33e80eb2d17f5414255fc4b78be600f8df5040084018dbb5abe25e8` |

前三份输入准备齐全后运行 `make verify-public`。各脚本从本机读取文件，重算结果并与页面快照比较。只复算其中一组时，可直接运行对应命令。

```sh
.venv/bin/python scripts/study_approval_queue.py --check
.venv/bin/python scripts/verify_approval_oracle.py
.venv/bin/python scripts/study_public_entitlements.py --check
.venv/bin/python scripts/verify_entitlements_oracle.py --page
.venv/bin/python scripts/study_iam_replay.py --check
```

如需运行完整 IAM 索引集成测试，先用 `.venv/bin/python -m accessrisk.iam_map` 在本机建立索引。LANL 分片单独计算。使用独立输出文件，避免覆盖随仓库分发的结果。

```sh
.venv/bin/python scripts/lanl_review_stability.py --output runs/lanl-reference.json
.venv/bin/python scripts/lanl_review_stability.py --sweep --output runs/lanl-budgets.json
```

## 可选 CERT 加载器

[Insider Threat Test Dataset](https://doi.org/10.1184/R1/12841247.v1) 是 Carnegie Mellon University 发布的合成数据。仓库只保留 r4.2 的[两源加载器](../src/accessrisk/dataset.py)、[设备扩展](../src/accessrisk/device.py)和分析代码。原日志、答案归档、逐条调查记录和历史案件清单均不分发。若另行取得与代码所列摘要一致的 `logon.csv`、`file.csv`、`answers.tar.bz2`，放到 `data/raw/` 后可按下列命令离线运行。设备扩展还需要 `device.csv`。

```sh
.venv/bin/python -m accessrisk.dataset --offline
.venv/bin/accessrisk-replay
.venv/bin/python -m accessrisk.device --offline
.venv/bin/python -m accessrisk.device_ablation
```

历史案件评测模块依赖另行生成的案件清单，不能靠空目录还原旧队列。验证行为排序和证据逻辑时，可直接运行 `.venv/bin/python scripts/synthetic_replay.py`。
