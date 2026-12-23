# 同岗权限的区域交集

打开 [E101 的申请](https://bryanxu3.github.io/AccessRisk/governance.html#request/wide)，在“同岗对照”里展开“逐区查看持有人数”。林澄常驻华东，申请四区订单管理权限 180 天。演练日为 2026 年 12 月 13 日，和他同部门、同岗位、同常驻区域的其他在职员工共 9 人。

| 核对订单导出时问的问题 | 人数 | 计算方法 |
|---|---:|---|
| 谁能导出华东订单？ | 6/9 | E103、E105、E106、E107、E110、E111 各计一次 |
| 这 9 人中，谁能导出华南、西区或华北订单？ | 各区均为 0/9 | 逐区查同一批人，分母保持不变 |
| 谁能独自导出四区订单？ | 0/9 | 对每个人逐区核对，四区都具备这项操作才计入 |

同一个人的多条授权可以合并，不同人的权限不能相加。[E104](https://bryanxu3.github.io/AccessRisk/governance.html#inventory/duplicate) 的订单查询有直接授权和组授权两条路径，在 E101 的查询人数里只计一次。试撤其中一条，另一条仍能查。

试撤多条来源时，每项操作的范围可能不同。例如 E108 同时试撤华东旧组与华南派单组，订单查询涉及两区，导出只涉及华东。

## 怎么找到那条跨区授权

在[常驻华南、能导出华东订单的调岗员工](https://bryanxu3.github.io/AccessRisk/governance.html#directory?office=south&area=east&action=order_export&status=moved)中展开 E108。华东来自旧岗权限组，华南来自派单组。用[华南的订单管理角色](https://bryanxu3.github.io/AccessRisk/governance.html#directory?role=order_admin&area=south)筛选没有匹配项。过滤器要求角色、功能、字段和区域能沿着同一条来源成立。

在[订单只读入口](https://bryanxu3.github.io/AccessRisk/governance.html#directory?role=orders&mode=entry)有 3 人，[算上继承](https://bryanxu3.github.io/AccessRisk/governance.html#directory?role=orders)为 10 人。E108 可以从两种路径到达不同区域，人数只算一次。筛选链接只保存枚举条件，不会把姓名等搜索内容放入地址栏。若计划改共享定义，再查看[多人的职责与日期](SHARED_REVIEW.md)。

## 为什么地图里有 8 人

打开[订单导出文件中的手机号](https://bryanxu3.github.io/AccessRisk/governance.html#map/order_export_file.phone)，可看到“潜在可见”共 8 人。除了表中的 6 人，还有两人需要核查。[E108](https://bryanxu3.github.io/AccessRisk/governance.html#inventory/transfer) 已调往华南，华东旧组仍在。[E109](https://bryanxu3.github.io/AccessRisk/governance.html#inventory/departed) 已离职，仍有一条未到期的订单管理授权。地图保留这两条线索，方便追查残留。二人都不属于 E101 在华东的在职同岗。

这个字段分支有 3 条成功导出记录，涉及 E103、E105 和 E108。[E107](https://bryanxu3.github.io/AccessRisk/governance.html#inventory/denied) 有导出能力，5 天前的尝试被拒绝。成功操作只说明功能调用成功，不能证明读过哪一行、文件送达给谁。若改看[手机号源字段](https://bryanxu3.github.io/AccessRisk/governance.html#map/customer.phone)，还会看到脱敏查询等其他分支。

## 同岗比例不能替工单做决定

林澄的任务只需华东订单查询 30 天。即使本区多数同事能导出，也没有理由给他增加下载能力。下表按“操作 × 字段 × 区域”计项。把同一角色换个区域，处理建议就可能改变。

| 试算输入 | 按任务逐日检查 | 处理 |
|---|---|---|
| E101，订单管理 `order_admin`，四区，180 天 | 华东查询已覆盖，另有 51 项超出职责，期限也过长 | `narrow`，改为华东订单只读 30 天 |
| E101，订单只读 `orders`，华东，30 天 | 净新增 6 项，加上原有看板 3 项，合计 9 项 | `ready`，可提交独立复核 |
| E101，订单只读 `orders`，华南，30 天 | 多给了华南 6 项，华东必需的 6 项仍缺 | `realign`，改选华东，不能保留错区权限再补一份 |
| [E112 的预设申请](https://bryanxu3.github.io/AccessRisk/governance.html#request/renew)，在[本机工作台](../README.zh-CN.md#本机复算)将角色改为客户核对 `contacts`，本区，30 天 | 多出客户核对 4 项。原有查询只能再用 3 天，第 4 天起缺 6 项 | `realign`，退回重选角色并核对衔接日 |

同岗人数只看演练日。任务覆盖按天检查，含起始日，不含截止日。有 1 至 4 名同岗时，页面提示样本不足。

判断闲置还要回看操作记录。[年结备岗 E202](https://bryanxu3.github.io/AccessRisk/governance.html#inventory/seasonal) 没有其他同岗可比，不显示比例。其华北对账与付款复核最近一次成功都在 173 天前，落在 365 天年结观察期内。其他地区或操作仍按 90 天观察。当前任务还需 45 天，应核对下一次排班与替补安排。

## 一条命令复算

在项目根目录执行以下命令。加 `--json` 可取结构化结果。无需启动工作台，遇到首个差异即报告输入和不一致的项目并以非零状态退出。

```sh
.venv/bin/python scripts/verify_peer_scopes.py
```

| 单角色申请的计数口径 | 输入组数 | 任务有缺口且（越界或超期） | 其中判为 `realign` |
|---|---:|---:|---:|
| 分别试算 `home` 和具体区域名 | 4,104 | 1,539 | 835 |
| 合并同一人的 `home` 与本区名 | 3,420 | 1,306 | 713 |

对 20 人逐一试算比任务期限短 1 天、等长和长 1 天的申请。不足 1 天按 1 天算，同一人去掉重复天数后，共有 57 种人员与天数组合。每组试 12 个角色、6 种范围写法（`all`、`home` 和四个区域名），共 57 × 12 × 6 组。合并同义输入后，每组只含 5 种实际范围。另查 22 组当日有效来源的非空试撤组合。E101 的 180 天预设单列，未计入表内。

[复算脚本](../scripts/verify_peer_scopes.py)从[原始人员、职责和角色](../src/accessrisk/enterprise_fixture.py)展开继承关系，逐日按授权起止日期重建每人的操作和区域。它逐项核对[审核结果](../src/accessrisk/governance.py)中的同岗分母、小样本标记、本区人数、逐区人数、能独自覆盖全部所选区域的人数，以及申请或试撤前后的操作范围与任务缺口。

为核对 `realign`，脚本另行枚举职责允许的角色组合，检查能否在任务期内补齐缺口且不引入冲突。当前样例将旧版报表导出视为证据不全。证据不全、职责冲突、已有超配或目录中没有可行组合时，优先处理这些问题。因此 1,539 组中有 835 组判为退回重选。

本轮核对差异为 0。[负对照测试](../tests/test_peer_scopes.py)另构造了各区均为 2 人、四区交集仅 1 人的例子。故意改错人数、到期缺口或重选决策时，核对会失败。

**验证边界**　脚本核对这份合成目录中的操作、区域和时间，不检验岗位政策本身是否合理，也不能估计企业实际发生率。地图和日志观察期用于解释案例。要确认数据库实际返回了哪些行列，见[授权验收](PG_GRANT_ACCEPTANCE.md)。
