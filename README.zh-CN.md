# AccessRisk

[开通前审核](https://bryanxu3.github.io/AccessRisk/governance.html#request/wide) · [English](README.md)

AccessRisk 在合成业务目录中核对一项权限的三个阶段。申请时，角色能覆盖哪些任务、字段和区域？开通后，数据库实际返回什么？撤销角色时，继承关系还留下什么权限，正在执行的任务会不会中断？

下载仓库后，直接用浏览器打开 `web/governance.html`。保留整个 `web/` 目录，页面会按需加载同目录的脚本、样式和实验快照。离线浏览无需账号、数据库或模型服务。

## 只能复核十分之一的申请，先看哪些？

用 OpenML 4135 的 32,769 份历史申请，固定 3,276 个复核名额，观察有多少份历史未获批申请进入队列。保持测试申请、训练量、名额不变，只改变训练中能看到的经理和资源。

| 训练条件 | 逻辑回归命中 | 提升树命中 | 提升树减逻辑回归 |
| --- | ---: | ---: | ---: |
| 等量训练对照 | 1,092 | **1,141** | +49 |
| 经理与资源都没出现过 | **535.75** | 474.42 | −61.33 |

表中为主划分结果。截止处同分时按随机打破平局求期望，所以有小数。十次划分、三档预算、分格和统一排队都观察到反转。这些划分共用同一批数据。历史未获批不代表违规，模型结果只用来研究复核顺序。

**反转是模型造成的吗？** 原对照同时换了特征和模型。[补充实验](research/representation_check/)固定 10% 名额，保留逻辑回归、改用 32 项历史统计，10 次划分全部反转。固定这 32 项统计、只把逻辑回归换成提升树，仅 2 次反转。但去掉经理和资源历史，固定剩下 20 项岗位统计再换模型，10 次又全部反转。模型表现取决于特征组合。

[切换预算与划分](https://bryanxu3.github.io/BryanXu3/?lang=zh#transfer) · [实验方法](research/review_transfer/) · [用自己的脱敏评分表对比排队方式](research/review_transfer/pooling/) · [打开离线试算工具](https://bryanxu3.github.io/BryanXu3/tools.html?lang=zh#queue)

```sh
python3 -I -S -B research/review_transfer/verify.py
python3 -I -S -B research/review_transfer/pooling/verify.py
python3 -I -S -B research/representation_check/verify.py
```

## 从一张申请开始

客服 E101 申请 180 天的四区订单管理权限，任务只要求核对华东售后工单。工作台把一项权限定义为 **操作 × 字段 × 区域** 的一个组合。

1. 在「开通前审核」查看原申请。角色覆盖 60 项，扣除已有的 3 项，净新增 57 项，其中 51 项超出任务允许范围。
2. 展开同岗对照。9 名同事中有 6 人能在本区导出订单，没有人能同时覆盖四区。
3. 点击「试算建议方案」，本区订单只读角色新增 6 项。切到「授权验收」，核对直接授权与继承组叠加时实际可见的字段。

工作台只生成模拟结论和回执。上述数字描述合成目录内的覆盖范围，不能换算成泄露概率或生产风险降幅。

## 本机复算

使用 Python 3.12 和 uv，以下命令在仓库根目录执行。Python 服务和部分测试使用 POSIX 接口，建议在 macOS 或 Linux 运行。

```sh
uv sync --locked --python 3.12
.venv/bin/python -m accessrisk.replay_server --port 18860
```

打开[本机工作台](http://127.0.0.1:18860/governance.html#request/wide)。状态栏显示「本机复算可用」后，可以调整角色、区域和期限，由 Python 重新计算。本机服务只监听回环地址，运行时会在 `runs/` 中创建本地状态。结束时按 Ctrl+C。

```sh
.venv/bin/python scripts/rehearse_access.py --check
.venv/bin/python scripts/synthetic_replay.py
make verify
```

第一条命令从[四张 CSV](examples/access-review/csv)重新生成 11 张工单的结论并与快照比较。第二条命令从零生成登录和拷贝事件，比较四种排序并核验事件引用。`make verify` 复算合成研究，运行 pytest 和 Ruff。缺少完整 IAM 数据与本地索引时，pytest 会标出一项可选集成测试。

## 实验与代码

| 研究问题 | 复核位置 | 结论适用范围 |
| --- | --- | --- |
| 角色组合能否少给权限，同时满足任务？ | [最小授权搜索](project-docs/LEAST_PRIVILEGE.md) · [共享角色调整](project-docs/SHARED_REVIEW.md) | 只在指定角色目录、业务规则和期限内比较候选方案 |
| 只比返回值，会漏掉哪些错误？ | [字段与记录实验](project-docs/FIELD_TRIALS.md) · [工单联查](project-docs/CASE_PAIRING.md) | SQLite 合成视图。订单与客户关联错误时，客户等级仍可能恰好相同 |
| 角色移除后哪些任务会中断？ | [批量盘点](project-docs/GOVERNANCE_BATCH.md) · [四表输入](project-docs/REVIEW_INTAKE.md) | 5,000 人的合成组织。按来源逐日模拟失效、调岗和职责互斥 |
| 授权变化如何影响已发生的读取？ | [证据回放](https://bryanxu3.github.io/AccessRisk/review.html) · [时点实验](https://bryanxu3.github.io/AccessRisk/drift-lab.html) · [授权上下界](https://bryanxu3.github.io/AccessRisk/bounds.html) | 受控 PostgreSQL 与 Keycloak 实验记录，区分事件发生时间和证据可见时间 |
| 复核名额不足时怎样比较队列？ | [历史申请排序](project-docs/APPROVAL_QUEUE.md) · [认证队列稳定性](project-docs/LANL_REVIEW_STABILITY.md) | 前者以历史未获批为目标，后者没有事故标签，衡量名单重合程度 |
| 模型如何在两次查询内选择证据？ | [选源对照](project-docs/ROUTING_COMPARISON.md) · [验证代码](src/accessrisk/v3_investigation.py) | 模型选择查询来源，Python 核验引用并裁决。默认验证使用已记录的选择 |

[复现指南](project-docs/REPRODUCE.md)列出输入、命令、预期结果和需要额外环境的步骤。[数据来源](project-docs/DATA_SOURCES.md)说明合成样本、受控测量与第三方汇总的区别。仓库不分发第三方逐条记录。
