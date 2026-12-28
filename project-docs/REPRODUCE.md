# 研究复现

从仓库根目录运行以下命令。核心实验使用 Python 3.12、DuckDB、SQLite、NumPy、pandas 和 scikit-learn。版本由 [uv.lock](../uv.lock) 固定。静态工作台直接读取同目录的 JS 快照，修改 Python 源码后不会自动改变已有页面。

```sh
uv sync --python 3.12 --locked
.venv/bin/python -I -c 'import accessrisk; print(accessrisk.__file__)'
make verify
```

导入位置应落在当前仓库的 `src/accessrisk`。`make verify` 依次运行合成实验的快照对照、独立核对脚本、pytest 和 Ruff。若使用自定义虚拟环境，向 make 传入 `LAB_PYTHON` 指定该环境的解释器。以下各节也可分别运行。

## 权限治理

```sh
make verify-studies
.venv/bin/python scripts/rehearse_access.py --check
```

第一条命令在 SQLite 内构建合成目录，逐组检查结果和页面快照。第二条只检查默认四表样例。试改输入时，按[四表规范](REVIEW_INTAKE.md)复制一份样例并指定单独的输出文件，浏览器在本地解析生成的 JSON。

| 核对项 | 参考输出 | 实现与方法 |
| --- | --- | --- |
| 目录和授权 | 14 个资产、63 个字段、22 张审核单。61 个字段的证据完整 | [字段目录](ENTERPRISE_CATALOG.md) · [授权规则](GOVERNANCE.md) · [目录变更](CATALOG_CHANGES.md) |
| 不完整工单 | 8 种候选任务，枚举 4,096 种证据状态。自适应提问在最坏情况下需要 3 次，固定问卷需要 4 次 | [任务证据](PURPOSE_REVIEW.md) · [独立核对](../scripts/verify_purpose_oracle.py) |
| 同岗与最小授权 | 同岗交集按人去重。E101 改为华东订单只读 30 天后，所需 6 项全部覆盖 | [同岗交集](PEER_SCOPES.md) · [角色搜索](LEAST_PRIVILEGE.md) |
| 查询与联查 | 32 个对账场景共 2,048 次字段试验。联查的 56 个案例中，按尾号关联返回了 8 个错误对象，其中 4 个结果值恰好一致 | [字段与行](FIELD_TRIALS.md) · [联查](CASE_PAIRING.md) · [字段扰动](INFLUENCE.md) |
| 批量盘点 | 固定种子 20261213，5,000 人、7,781 条当前有效授权。7,510 条可判断试撤，271 条缺证。60 条有任务的试撤仅在后续日期造成缺口 | [逐日计算](GOVERNANCE_BATCH.md) · [共享角色](SHARED_REVIEW.md) |

不同表使用不同计数单位。合成数据刻意包含超配、缺权和日志不全等条件。参考输出用于检查实现和反例，不能估计真实组织的违规比例。

### 同一共享组里的两名员工

[逐步复查](../research/grant_reconciliation/shared/README.md)从相同的双人初始授权出发，固定甲的华东和华北任务、乙的华南任务。用 `python3.12 -ISB research/grant_reconciliation/shared/verify_live.py` 独立核对保存的每格结果。要区分整体提交、回滚与等锁超时，按实验说明启动一次性 PostgreSQL 17 集群。

[比较调整顺序](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/team~commit-leave~1)时，事务内只测华东服务名称，提交或回滚后再查全量，二者分开计数。

运行 `python3.12 -ISB research/grant_reconciliation/shared/planner/run.py --case one_goal`，对比同一个终点下的两条路径。先看 `endpoint_only` 中出现的临时越权，再对照 `plan` 中的建议顺序。[规划器说明](../research/grant_reconciliation/shared/planner/README.md)列出了输入格式、证据不足时的处理与独立核对方法。

## 两笔撤权、一次续期和两名复核人

下面的命令在仓库根目录用 Python 3.12 标准库运行，无需启动服务或连接企业目录。

```sh
python3.12 -ISB research/joint_withdrawal/run.py --employee S02375 --remove 1 2
python3.12 -ISB research/withdrawal_calendar/run.py --example C01 --remove 1 2
python3.12 -ISB research/withdrawal_calendar/run.py --schedule 11111 11111 10101
python3.12 -ISB research/review_commit/run.py
```

1. 在[联合试算](https://bryanxu3.github.io/AccessRisk/governance.html#joint/S02375)中同时选中 G1、G2。`requested` 模拟两条一起撤销，新增 45 个必需权限项天的缺口。`recommended` 只撤 G1，G2 继续覆盖任务。切换“保留可选权限”或“优先消除职责冲突”时，求解的目标随之变化。
2. [续期案例 C01](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar)有两段各两天的缺口，每天影响 3 项。第三行对应[自己编排的五天](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~custom~11111.11111.10101)，三串数字依次表示任务、待撤来源和备用来源。1 表示有效。第二、四天没有备用授权，损失 6 项天。
3. 最后一行离线重建名册，核对[已记录的 72 场提交](../research/review_commit/observations.json)。运行时没有启动数据库。要重复双连接实测，按[数据库实验条件](../research/review_commit/README.md)准备本机镜像并加 `--postgres`。网页可直接[交换两人提交的顺序](https://bryanxu3.github.io/AccessRisk/governance.html#joint/race~delayed~AB~revision_today)。

### 核对候选池与替代方案

```sh
python3.12 -ISB research/withdrawal_calendar/options/run.py --example C05 --candidates 1 2 3 --preserve-optional
python3.12 -ISB research/withdrawal_calendar/options/run.py --example C06 --conflicts-first
python3.12 -ISB research/withdrawal_calendar/options/run.py --check
python3.12 -ISB scripts/verify_calendar_options.py
```

[C05](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~optional_trade~1.2.3~0~10) 的 `optimal_count` 为 2。保护可选权限时，G2 的 `reason` 为 `protected_optional`，G3 的 `alternative.difference` 为 `tie`。C06 的冲突优先方案撤回 G2，`remaining_conflict_region_days` 为 0。若只想算一个指定的撤权组合，可把候选集和开关一起换成 `--remove 1 2`。

第三条命令按天独立复核 500 种合成排期的 16,000 个决策，再与原名单上的 18,004 次推荐核对共有字段。最后一条需要 Node.js，对照网页端与 Python 的 160 个候选集与策略组合。逐次比对建议、可行数、并列数、保留理由、最早受影响的一组字段及可行替代方案。

### 在浏览器之外复核一次选择

在员工联合试算页面点击“导出本次试算 JSON”，用文件的实际路径运行 `python3.12 -ISB scripts/verify_joint_preview.py joint-preview-S02375.json`。[校验器](../scripts/verify_joint_preview.py)重建模拟授权与任务，逐日核对原有缺口、本次选择、推荐组合及两项策略开关。它不会拿导出文件里的汇总数当标准答案。校验成功只说明可由该版本模拟数据复现，不能证明文件作者或审批身份。

```sh
python3.12 -ISB scripts/verify_joint_preview.py --check
python3.12 -ISB research/joint_withdrawal/verify_web.py --check
python3.12 -ISB research/withdrawal_calendar/verify_web.py
```

后两行需要 Node.js。分别核对 4,501 人的 16,908 组可选组合和五天排期的 79,360 个逐日结果。`make verify-studies` 还会复算[结构变化实验](../research/withdrawal_transfer/README.md)。每项结论均限于列出的数据生成规则。

## 访问时点与证据补齐

```sh
.venv/bin/python scripts/learn_drift.py
.venv/bin/python scripts/learn_drift.py --grid
.venv/bin/python scripts/learn_drift.py --scope
.venv/bin/python scripts/study_bounds.py
.venv/bin/python -m pytest -q tests/test_review_view.py tests/test_routing_comparison.py
```

[证据导出器](../scripts/build_review_view.py)核对 [RELEASE.json](../RELEASE.json) 中的实验文件摘要，用 [V3 判定器](../src/accessrisk/v3_alignment.py)重新计算八次操作的两版结论。测试逐字节比对页面数据，并检验错误摘要和不一致的引用能否被发现。摘要只检查当前文件与清单的一致性。

以第 5 次读取为例，撤权发生在查询前 507 ms，相关证据到查询后 4,860 ms 才可见。首次取证截止于查询后 2,792 ms，此时撤权仍不可见，授权结论保留未知。补证后覆盖水位越过查询时刻，数据库读取结果不变，授权路径已经失效。第 7 次读取缺少独立应用回执，即使补齐 IAM 日志，执行结果仍然未知。

[敏感性实验](CLOCK_SENSITIVITY.md)固定同一条读取，组合 7 个撤权偏移、6 档时钟容差和 2 种回执条件，共 84 次重放。[候选路径](CLOCK_SCOPE.md)和[授权上下界](AUTHORIZATION_BOUNDS.md)分别检查无关变更及排序不确定性。它们共享原始样例，不能当作 84 个独立事件。

[选源对照](ROUTING_COMPARISON.md)使用相同的两次查询预算。默认测试向后端重放两轮已保存的工具选择，不调用模型。16 道原构造题中，先查数据库使有据结论数首轮从 7 增至 11，交换次序后从 8 增至 10。24 道补充题中两种模型策略两轮均为 22，未观察到同样的增益。

### 独立的 SQLite 对照

[SQLite 受控记录](../results/temporal-access-v1/native.json)包含七次查询，其中四个案例记录了分阶段取证结果。本机服务的 `GET /api/access-evidence` 会重新核对这四例。同一接口还提供另一组[合成基准](../results/temporal-access-v1/benchmark.json)的摘要。该基准包含 352 次候选读取，其中 288 次满足敏感资产且读取成功的计分条件，可用以下命令对照七天行为、最新关系与访问时点三种方法。

```sh
.venv/bin/python -m accessrisk.temporal_eval --output runs/temporal-replay.json
diff -u results/temporal-access-v1/benchmark.json runs/temporal-replay.json
```

## 合成行为排序

```sh
.venv/bin/python scripts/synthetic_replay.py
```

[生成器](../scripts/synthetic_replay.py)写入临时登录、拷贝事件，交给 [DuckDB 聚合器](../src/accessrisk/dataset.py)转换成账号日。64 个账号观察 40 天，按日期先后划分 24 天拟合、8 天开发、8 天测试。测试段 512 个账号日中有 4 个注入标注，分数计算不读取标签。每种方法每天最多选 5 条，测试段合计各选 40 条。

[排序器](../src/accessrisk/ranking.py)比较群体上尾、个人历史偏离及两种 Isolation Forest。个人历史只统计当前日之前的 30 天。固定输入的目的在于验证时间划分、查询预算和负例处理。4 条注入标注不足以得出模型优劣结论。

同一账号在 09:00 登录，09:08 发生同主机拷贝。以首次登录为起点，第二次查询在 30 分钟内找到了可引用的拷贝记录，返回 `observed`。改到当天后一次登录，已完整读取窗口却没有匹配，返回 `not_observed`。屏蔽拷贝源后返回 `insufficient`。后两种结果均不携带拷贝引用。详见[查询约束](../src/accessrisk/anchor_evidence.py)和[裁决逻辑](../src/accessrisk/chain_contract.py)。

## 需要额外环境的检查

- 浏览器回归使用 Playwright 和已安装的 Google Chrome。执行 `uv sync --locked --python 3.12 --group browser`，再运行 `make verify-browser`。[静态部署检查](../scripts/verify_static_site.py)会在浏览器里拦截请求，用本地文件模拟带项目子目录的站点，拒绝 API 和外部请求。其他脚本分别检查离线页面和临时回环服务。
- [PostgreSQL 授权验收](PG_GRANT_ACCEPTANCE.md)、[单连接归属](BINDING_REGRESSION.md)、[连接池归属](POOLED_POSTGRES.md)与[共享角色数据库实验](SHARED_REVIEW.md)保留了受控实验代码及结果。普通验证核对已有输入和记录。重新采集数据库证据需按对应章节准备隔离容器及指定版本的镜像。
- [第三方数据复算](DATA_SOURCES.md)单独准备文件。仓库已有 [UCI](PUBLIC_ENTITLEMENTS.md)、[OpenML](APPROVAL_QUEUE.md)、[IAM](IAM_REPLAY.md) 和 [LANL](LANL_REVIEW_STABILITY.md) 汇总。仅核对汇总的一致性无法证明第三方输入已重新导入。
