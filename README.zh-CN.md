# AccessRisk

AccessRisk 是一个最小权限审核工作台。开通前，按任务核对角色可读、可导出的字段和区域。复核时，试撤已有授权，查看谁会失去工作所需的权限。演示使用模拟组织，不会变更真实权限。

[审查最后一名调岗员工](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/fixed) · [对比扩区顺序](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/1) · [代理到期](https://bryanxu3.github.io/AccessRisk/shift-end.html#refresh) · [开通前审核](https://bryanxu3.github.io/AccessRisk/governance.html#request/wide) · [本机复算](#本机复算) · [English](README.md)

## 12 人的报价权限，为什么换了角色还要核对联系人？

HB6XF 从华东调往华南。员工需要接手本人和待分配的报价，还要看华南看板。旧的个人销售组会把两个区域的队列一起打开。把两个区域拆开后，华东关掉，华南保留两类报价。**工单能说明工作需要，增加华南公司资格还要单独审批。**

[![HB6XF 在公司变更获批后的三个步骤与六项实际权限变化](docs/images/scope.png)](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded)

[原目录里无解的 12 人](research/quote_scope/README.md)，在业务方确认只读足够、看板调整获批的模拟条件下，保持公司范围可解决 **11 人**。最后一人另获公司批准后，35 项超额和 3 项缺口清零。Odoo Sales 和 Grafana 正反两轮各核对 105 个状态，原有 24 项必需权限在各检查点都还可用。这是开卷后的追加实验，沿用原有合成工单和判定。

[加入联系人维护职责](research/quote_scope/contacts/README.md)后，按报价模板重置账号会丢掉 21 项联系人编辑能力。保留联系人组又会在扩区时多开华南联系人的读写。公司与销售组调整时，通讯录需要独立的范围限制。

**权限收回了，改过的编号还在。** [晚一步加限制](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/1)时，普通账号能修改华南联系人。下一笔提交阻止了继续读写，[最后复查](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/4)仍能从数据库确认这次修改。[同时限制](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/safe/1)保住了原有 21 项联系人读写范围，该账号未多开南区联系人读写。[同一账号逐次核对](research/quote_scope/combined/README.md)覆盖 12 人、36 个检查点，另有一组 5 个检查点的对照。两条路径最终权限相同。

[试用离线审核命令](research/quote_scope/README.md#run-without-a-service) · [已有直授与团队授权如何互相影响](https://bryanxu3.github.io/AccessRisk/scope.html#RCQ7/expanded/1) · [从盲评开始](https://bryanxu3.github.io/AccessRisk/blind.html#LF77)

## 销售系统能改六次，看板能改三次，先处理谁？

[比较整单排期](https://bryanxu3.github.io/AccessRisk/waves.html#expanded/duties/6/3) · [查看五种同分方案](https://bryanxu3.github.io/AccessRisk/waves.html#fixed/coverage/3/4) · [核算方法与结果](research/quote_scope/waves/README.md)

两种排法都能消除 RCQ7 的职责冲突。优先补齐 HB6XF 代班所缺的 3 项权限，需要两次看板调整，本批共能办 5 人、撤 12 项超额。优先办更多人能办 6 人、撤 17 项超额，但华南代理仍不能正常接单。扩区获批后，169 组名额组合有 22 组出现这种取舍。结果由原 12 人的路径推算，按变更次数计，未实测批量操作和耗时。

## 昨天到期的授权，今天上班前能撤吗？

[权限复核清单](https://bryanxu3.github.io/AccessRisk/queue.html#T06) · [复核临时授权](https://bryanxu3.github.io/AccessRisk/term.html#T01/1) · [试排两张工单](https://bryanxu3.github.io/AccessRisk/settle.html#days/0/3/both/1/6/view) · [跨系统调岗](https://bryanxu3.github.io/AccessRisk/pair.html#E01/0)

[区域调度 LF77](https://bryanxu3.github.io/AccessRisk/blind.html#LF77) 的华南接单任务在导出的工单里已经到期。照单缩小公司范围，员工会失去本人和待分配两类报价。查到续期回执后，两项都要留。真正该撤的是华东看板查看组。

[![同一员工只看工单与核对回执后的两份方案，逐项核对权限变化](docs/images/blind.png)](https://bryanxu3.github.io/AccessRisk/blind.html#LF77)

48 份合成业务材料由两个隔离的同系列模型分别评审，评审时看不到现有授权和系统建议。[对比两种方案](https://bryanxu3.github.io/AccessRisk/blind.html#study)，37 人可判断，安全处理从 **20 人增至 25 人**，其中 11 人修正了原有问题。另 11 人需要补证或拆分职责。两轮隔离运行 Odoo 和 Grafana，每轮 136 个检查点，稳定后的实测结果一致。

**多一个人签字会更安全吗？** [先自己签一单](https://bryanxu3.github.io/AccessRisk/blind.html#sign/LF77)，再看[会签对照](research/blind_review/signoff/README.md)。另用四个隔离上下文模拟会签，固定 25 份原方案。只给原导出，即使要求两人同意，5 份不合格提案仍然都获签。补齐回执后，3 份退回修改，2 份暂停核实，另外 20 份均正常通过。

**只补查变更单，会漏掉什么？** 12 份变更全查完，仍有 3 份原样保留的提案会被误签。[试算不同的补查顺序](https://bryanxu3.github.io/AccessRisk/blind.html#sign/queue/9)或[漏掉一条提示](https://bryanxu3.github.io/AccessRisk/blind.html#sign/queue/9/LF77)。这是对已封存答卷的事后计算，按补查份数计量。

**两位评审一起看错了呢？** [把两份参考答案改成可以签字](https://bryanxu3.github.io/AccessRisk/blind.html#sign/reference/2/0)，再改第三份。若误签和误拦代价相同，补看回执的优势就会反转。也可以用[六份新答卷](research/blind_review/signoff/JOINT.md)分别按两位业务评审的判断复算。

[追查 12 人为何待审](https://bryanxu3.github.io/AccessRisk/blind.html#LY38P/limit/sales) · [试着漏掉续期回执](https://bryanxu3.github.io/AccessRisk/blind.html#LF77/missing/XKF2M) · [实验方法、边界与离线评审表](research/blind_review/README.md)

## 接单任务到期，两天后还得核数，哪些权限可以收回？

一名华东员工临时支援华南。12 月 31 日起，他不再接华南的订单，但仍需看两天报表。[先收回华南报价](https://bryanxu3.github.io/AccessRisk/term.html#T01/1)，[1 月 2 日再撤看板](https://bryanxu3.github.io/AccessRisk/term.html#T01/2)。点开每一项权限可以追到支持它的工单。

[![三张工单对齐生效日期，右侧展示需要调整的系统、权限和实测结果](docs/images/term.png)](https://bryanxu3.github.io/AccessRisk/term.html#T01/1)

| 复核环节 | 具体发现 |
| --- | --- |
| [工单到期](https://bryanxu3.github.io/AccessRisk/settle.html#days/0/3/both/1/6/view) | 在 3,570 种限定排期中，到期即撤有 1,372 种会误撤。等到当天没有任何华南工单才清空，有 1,008 种会多留。按在期任务重算与逐日参照一致。 |
| [交接续办](https://bryanxu3.github.io/AccessRisk/term.html#T05/0) | [三组配对实测](research/term_review/handoff_lab/README.md)。照旧单继续，可能重复操作、误撤[已续期的看板](https://bryanxu3.github.io/AccessRisk/term.html#T06/0)，也可能漏掉[个人直授](https://bryanxu3.github.io/AccessRisk/term.html#T07/0)。后两人停下待审时仍多留两项、三项权限。重新模拟审批并逐步复核后，三人均符合任务要求。 |
| [实际回读](https://bryanxu3.github.io/AccessRisk/settle.html#probe/remove_team/0/0) | 两次独立启动 Odoo Sales 和 Grafana，48 个检查点结果一致。另做 36 个账号样本的看板实验，撤权的 12 个样本首次搜索仍有结果，但点开都已返回 403。 |

```sh
python3.12 -ISB research/term_review/run.py --case T01
python3.12 -ISB research/term_review/handoff_lab/run.py --case T06
```

从[复核清单](research/term_review/desk/README.md)按部门、岗位和状态筛选。14 人中 13 人可比较，1 人缺资料。以“员工和权限项”配对计数，7 项超额中有 5 项仍在等重审。

[本机练习](research/term_review/README.md#reproduce-without-any-services)使用四张规范化 CSV 和一份独立核对清单。把两张任务单改成同日到期，观察建议如何合并。实验只改隔离实例里的合成账号。工具不写入企业系统，也不根据最后一张工单到期推断员工离岗。

## 同一个销售组，要给三个人一起换角色吗？

[T12 客户代表](https://bryanxu3.github.io/AccessRisk/queue.html#T12)只需要本人报价，旧组还允许看 3 张待分配报价。把三人[一起换到实验新增的本人只读组](https://bryanxu3.github.io/AccessRisk/split.html#bulk/1)，T12 的超额消失了，T13 却无法接单。T14 失去的是可选权限，两人都超出这次申请范围。

只改 T12 时，[先加新组](https://bryanxu3.github.io/AccessRisk/split.html#add/1)仍能看到 4 张，[先退旧组](https://bryanxu3.github.io/AccessRisk/split.html#drop/1)会暂时连本人报价也读不到。[一次提交完成替换](https://bryanxu3.github.io/AccessRisk/split.html#replace/1)后，T12 只读到本人 1 张，另外两人各保留 4 张。模型层的创建和写入许可也随之消失，所以必须单独确认岗位是否允许只读。

[复跑与修改合成输入](research/role_split/README.md) · [18 张报价的逐条记录](research/role_split/observed.json) · [一次回滚的对照](https://bryanxu3.github.io/AccessRisk/split.html#rollback/1)

```sh
python3.12 -ISB research/role_split/run.py --check
```

## 调岗后，旧区域的销售看板还能打开吗？

华东接单员已经看不到华南报价。[撤掉个人直授](https://bryanxu3.github.io/AccessRisk/pair.html#E01/2)后，团队依然允许查看华南看板。[再退出团队](https://bryanxu3.github.io/AccessRisk/pair.html#E01/3)，搜索里一度还有标题，但用本人账号打开已返回 403。

[![同一员工在报价系统和销售看板的权限变化](docs/images/pair.png)](https://bryanxu3.github.io/AccessRisk/pair.html#E01/3)

[跨系统实验](research/paired_review/README.md)把部门、岗位、有效业务单和两套账号绑定起来，在 576 个组合配置中寻找满足任务的最小权限方案。10 名合成员工中，6 人有整改建议，2 人需要先拆角色或职责，1 人身份待核，1 人保持原状。用本地 Odoo 和 Grafana 开源版复核了 23 个检查点，另设 4 个对照检查点。[同样的三项变更](https://bryanxu3.github.io/AccessRisk/pair.html#E02/2)，调整顺序后既保留查看能力，又把职责冲突从 2 步降到 0 步。

```sh
python3.12 -ISB research/paired_review/run.py --case E02
```

## 撤掉一个组，为什么反而多看一张报价单？

华东接单员同时有个人销售和开票权限，可以读本人和待分配的两张报价单。[撤掉个人销售组](https://bryanxu3.github.io/AccessRisk/odoo.html#C09/invoice/A.peer)，同事的报价单也能读了。开票组仍提供读取权，个人销售组附带的单据限制却随之消失。实际提交的 33 组单步调整中，20 组缩小可读范围，9 组不变，4 组反而扩大。

[![Odoo 实测。只保留开票组后，华东同事的报价单变为可读。](docs/images/odoo.png)](https://bryanxu3.github.io/AccessRisk/odoo.html#C09/invoice/A.peer)

[另看 8 人调岗复核](https://bryanxu3.github.io/AccessRisk/odoo.html#C05/primary/B.pool)。只查主公司会漏报 1 人、误报 1 人。切到全部获准公司后，每人查 6 张指定报价单，结果与 48 次逐张读状态一致。[接入记录](research/odoo_sales/README.md)提供安装、调用耗时、表格练习和撤组顺序推演。实验运行了 Odoo Community 18 销售模块与 PostgreSQL，岗位和单据均为合成样本。

```sh
python3.12 -ISB research/odoo_sales/audit.py --case C05
python3.12 -ISB research/odoo_sales/order.py
```

## 人已调岗，哪些权限今天撤，哪些留到交接结束？

客服从华东调到华南，旧工单还要处理四天。**现在有两条路径能查华东订单，其中一条两天后到期。** 今天直接撤掉另一条，第三天就会断档。沿用旧管理组，又会保留导出和明文手机号权限。

1. [比较交接方案](https://bryanxu3.github.io/AccessRisk/governance.html#transition/handover~plan~0)。从排班查到操作、字段、区域和实际授权路径。
2. [切换付款岗位](https://bryanxu3.github.io/AccessRisk/governance.html#transition/rotation~plan~1)。先开会同时拥有经办和复核权，先撤会中断对账。
3. [核对变更结果](https://bryanxu3.github.io/AccessRisk/governance.html#transition/receipt~extra)。六条授权来源都与计划相符，仍有一项明文字段越界可见。

[全期规划](research/role_transition/README.md)在 324 种客服配置中找到 258 种可行安排，其中 38 种用逐段优化会走进死路。[离线表格流程](research/transition_review/README.md)可核对输入清单、日期和变更后的实际字段结果。人员和排班全部为合成样例，工具不执行变更。

[闲置复核](https://bryanxu3.github.io/AccessRisk/governance.html#transition/activity~90~12)另用公开 IAM-UEBA 日志。12 期内，16,030 个有登录历史且连续 90 天未登录的去重账号中，有 730 个至少一次在随后 30 天重新登录。平台登录无法确定具体岗位权限是否必要。

```sh
python3.12 -ISB research/role_transition/run.py --case handover
python3.12 -ISB research/transition_review/acceptance.py
```

## 先改共享组，还是先让乙退组？

甲要查华东、华北的订单，乙只需查华南。两人所在的共享组目前覆盖华南。下面两种顺序的最终权限相同，差别在第一步。

- **先把共享组改到华东。** 甲的权限已经符合岗位要求，乙在退组前却能额外读取华东的六个字段。
- **[让乙先退组](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/team~leave-first~1)。** 乙靠直接授权仍能查华南。再把共享组改到华东，乙就不会多拿权限。

[追踪乙能否读到华东的手机尾号](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/team~group-first~1?cell=east.phone)。并排看两条路径中间的一步，点开任一结果，就能在该检查点的 56 项查询中找到对应记录。两条路径的起点和终点均返回 0 行。

[PostgreSQL 双账号实验](research/grant_reconciliation/shared/README.md)在 50 个检查点逐项核对了 2,800 次读取。事务提交或回滚前，另做了 16 次单字段查询，其中 12 次等锁超时，无法据此判断能否读取。

在仓库根目录用 Python 3.12 运行[离线规划器](research/grant_reconciliation/shared/planner/README.md)。对照两条路径第一步的 `new_extra`。`endpoint_only` 列出乙（`P002`）多出的六项读取权，`plan` 里这一项为空。

```sh
python3.12 -ISB research/grant_reconciliation/shared/planner/run.py --case one_goal
```

## 28 格权限，先查哪六格？

[先看三项观测](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~497~3)，还有 15 种其他配置与目标相符。在 [1,024 种 PostgreSQL 配置](research/grant_reconciliation/audit/README.md)里，选对六格就能唯一识别目标。把空结果和无查询权限合并后，最少得查九格。

960 组最小方案里，[576 组在目标配置下只返回一个可见值，且看不到手机尾号](research/grant_reconciliation/audit/EXPOSURE.md)。它们仍会查询手机列。[手工改动一格未测权限](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~leak~6)，就能看到为什么不能只凭模型通过就关闭真实工单。

```sh
python3.12 -ISB research/grant_reconciliation/audit/run.py --case 1009 --budget 6
python3.12 -ISB research/grant_reconciliation/audit/minimize.py --check
```

## 核对订单进度，需要导出明细吗？

客服 E101 只需在 30 天内核对华东的售后工单。申请单却照搬了师傅的「订单管理」角色（`order_admin`），覆盖四个区域，有效期 180 天，还能批量导出订单、查看完整手机号。

图中每个色块代表一项权限，按 **操作 × 字段 × 区域** 计数。原申请覆盖 60 项，其中 3 项与已有的看板权限重合。**净新增的 57 项中，任务只需要 6 项，另外 51 项超出岗位允许范围。**

[![E101 的申请矩阵。绿色为任务必需的 6 项，红色为新增超配的 51 项，蓝色为已有的 3 项。](docs/images/review.png)](https://bryanxu3.github.io/AccessRisk/governance.html#request/wide)

点击「**试算建议方案**」，改为华东「订单只读」（`orders`）30 天。新方案只增加查询所需的 6 个字段，包括售后进度和收件手机号后四位。原有的 3 项看板权限仍然保留。

## 谁能导出手机号？

从[数据地图里的订单导出文件](https://bryanxu3.github.io/AccessRisk/governance.html#map/order_export_file.phone)反查手机号字段，能找到 **8 名潜在持有人**。其中 6 人是 E101 在华东的同岗同事，另外两人分别是调岗后还在旧组的 E108、离职后仍有授权记录的 E109。[审计日志](project-docs/PEER_SCOPES.md)记录了这条路径上的 3 次成功导出。仅凭这些日志，无法确定每份文件包含哪些行、最终交给了谁。

## 存量复核时，撤掉一条授权会怎样？

| 打开案例 | 复核时看什么 |
| --- | --- |
| [导出闲置 · E103](https://bryanxu3.github.io/AccessRisk/governance.html#inventory/unused) | 上一次成功导出在 119 天前。若直接移除这个[共享角色](project-docs/SHARED_REVIEW.md)，E103 连昨天还在用的订单查询也会失去。 |
| [跨区调岗 · E108](https://bryanxu3.github.io/AccessRisk/governance.html#inventory/transfer) | 只退出旧岗位的组，可以撤掉华东的 15 项权限，保留华南工作需要的全部 6 项。 |
| [备用授权到期 · S00116](https://bryanxu3.github.io/AccessRisk/governance.html#batch/S00116) | 撤掉直接授权，当天仍能看报表。但剩下的组授权只能用 45 天，任务最后 15 天会出现缺口。 |

**数据库实际能读到什么？** 一项独立的 [PostgreSQL 验收实验](project-docs/PG_GRANT_ACCEPTANCE.md)用合成订单核对 E101 的华东六列要求。[叠加组授权](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/inherited)后，华东、华南各能读到 7 列。[撤掉直接角色](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/residual)后，两区仍各有 3 列可读。演示页回放的是实测查询结果。

### 可读总数相同，员工还能完成工作吗？

[继续承担华东查单任务](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/working~residual)。撤掉直接角色后，组授权仍能读到 6 项，逐项核对却少了 4 项必需权限，也多了 4 项不该开放的权限。

在独立的单组实验里[换一列或换一个区域](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/grid~547~1)。两条 PostgreSQL 连接分别用普通查询和预备语句，1,024 种配置的观测结果一致。每份结果对照 15 种在岗区域组合，有 1,440 组总数相同，其中仅 15 组逐项匹配。[查看实测方法与复现命令](research/grant_reconciliation/database/README.md)。

## 两条权限单独都能撤，一起撤会怎样？

打开 [S02375 的试算](https://bryanxu3.github.io/AccessRisk/governance.html#joint/S02375)，分别勾选 G1、G2，再同时勾选。单独撤销任何一条，另一条都能覆盖整个任务期。一起撤掉后，备用授权只能支撑 45 天。60 天的任务还剩 15 天，3 个看板字段都用不了，合计损失 **45 个权限项天**。

5,000 名模拟员工中有 4,501 人具备联合试算条件。880 人至少有两条来源可以单独撤销。直接合并这些决定，**813 人会新增缺口**。按[联合试算](research/joint_withdrawal/README.md)的默认目标搜索组合，可消除 146,377 个超范围权限项天，没有新增必需权限损失。原有的 55,278 个缺权项天另计。

| 试一试 | 可以核对什么 |
| --- | --- |
| [两名管理员同时提交](https://bryanxu3.github.io/AccessRisk/governance.html#joint/race~delayed~AB~revision_today) | [72 次本地 PostgreSQL 实测](research/review_commit/README.md)中，版本变化时只复查今天，12 种安排里仍有 2 种产生缺口。复查完整任务期，这 12 种都没有新增缺口。 |
| [备用授权断了两次](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar) | 今天和最后一天都能用，中间却有两段各两天的空档。[按实际有效区间计算](research/withdrawal_calendar/README.md)，也能自定五天排期进行对照。 |
| [为什么留下 G2](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~optional_trade~1.2.3~0~10) | 开启可选权限保护后，撤 G1 和撤 G3 同样可行。G2 单独覆盖了 8 天的可选看板权限。点开[保留理由与替代方案](research/withdrawal_calendar/options/README.md)，可以核对具体字段和日期。 |
| [改变角色重叠方式](https://bryanxu3.github.io/AccessRisk/governance.html#joint/study) | 一条贪心规则在三份新名单上都选出了最优解。[改动授权组合和到期日](research/withdrawal_transfer/README.md)后，1,190 种合格结构中有 17 种无论按什么顺序处理都比穷举结果差。 |
| [试算两轮代班](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~scale~D08~00) | 54 份授权中，建议撤掉 14 份，减少 84 项天越界，仍有 13 区天职责冲突。改为优先消除冲突，能消除这 13 区天，代价是再损失 39 项天可选能力。 |
| [移动交接日期](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~scale~D05~00~8192~11.19) | 从 64 份授权中保留两份就有机会覆盖 33 天，共 528 种并列最优组合。查看[如何精确计数](research/withdrawal_calendar/compact/README.md)，以及[哪些排期会超过上限](research/withdrawal_calendar/compact/order/README.md)。 |

样本刻意构造了重复授权。上述结果仅描述这批合成数据和受控数据库实验，系统不会连接企业 IAM 执行撤权。

## 本机复算

保留完整的 `web/` 目录，直接用浏览器打开 `web/governance.html` 即可离线查看预设案例。要自行调整角色、区域或期限，在 macOS 或 Linux 上准备好 Python 3.12 和 [uv](https://docs.astral.sh/uv/)，从仓库根目录运行以下命令。

```sh
uv sync --locked --python 3.12
.venv/bin/python -m accessrisk.replay_server --port 18860
```

打开[本机工作台](http://127.0.0.1:18860/governance.html#request/wide)，点击「调整申请」。保留「订单管理」，把范围改为华南，期限改为 30 天。华南的 15 项全部超出职责，华东必需的 6 项却仍然缺失。服务只监听本机回环地址，按 Ctrl+C 停止。

## 用自己的排班试算撤权

准备[任务和授权两张代号表](examples/schedule-review/README.md)，用 macOS 或 Linux 上的 Python 3.12 即可生成 JSON。工具只读，部分人员无法给出建议时退出码为 3。

```sh
python3.12 -ISB scripts/review_schedule.py examples/schedule-review/csv --as-of 2026-12-13
```

[查看 P008 的默认方案](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~scale~D08~10)。保护可选工作时，减少 60 项天越界，仍有 13 区天职责冲突。加上 `--allow-optional-loss --conflicts-first` 可消除全部冲突，代价是失去 51 项天可选权限。两种方案都列出 12 月 26 日原本就缺少的四个审批字段。

**保留某项授权是唯一解吗？** [反过来试一次](https://bryanxu3.github.io/AccessRisk/schedule.html#P001-G2)。单独撤回 P001 的 G2 会新增 12 项天缺口。保留 G1 并撤回 G2，工作仍然完整，收益相同。换成 [P008 的 G16](https://bryanxu3.github.io/AccessRisk/schedule.html#P008-G16)，即使其他来源全留，也会新增 6 项天必需缺口。

给两条命令加上 `--html zh` 或 `--html en` 可生成离线报告。下面的[单项解释](examples/schedule-review/explanation/README.md)先只翻转这一项，再固定相反选择重新优化其余来源。

```sh
python3.12 -ISB scripts/explain_schedule.py examples/schedule-review/csv --as-of 2026-12-13 --subject P001 --source 2 --html zh > review.html
```

## 从四张 CSV 到一份复核报告

1. [四张 CSV 样表](examples/access-review/csv/)分别记录人员与任务、授权来源、活动记录和待审工单。自行修改时只使用合成编号。
2. 工作台先[展开角色继承关系](src/accessrisk/enterprise_iam.py)，再[核对任务覆盖、有效期和职责冲突](src/accessrisk/governance.py)。[搜索授权组合](src/accessrisk/least_privilege.py)时，先选额外权限最少的方案，再比新增角色数。
3. 在 [JSON 报告](examples/access-review/report.json)中对照 R003 和 R004。单个综合角色会给出 13 项权限，两个范围更窄的角色组合起来，刚好满足所需的 10 项。报告逐单列出变更前后的权限、任务缺口和审核建议。

```sh
.venv/bin/python scripts/rehearse_access.py --check
.venv/bin/python scripts/study_governance.py --check
make verify
```

第一条命令复算 CSV 样本中的 5 张开通申请和 6 张存量复核单，第二条核对另一组独立的 22 个工作台预设。还可以[改动一条操作记录](project-docs/REVIEW_INTAKE.md)，比较同一次导出被拒绝或成功时，复核建议有什么不同。

## 验证结果与适用范围

- [最小授权搜索](project-docs/LEAST_PRIVILEGE.md)在 5,000 个合成请求上的结果与独立穷举一致。搜索范围最多为 18 个候选授权、4,096 项不同权限。
- [批量盘点](project-docs/GOVERNANCE_BATCH.md)逐条试撤了 7,510 条可核对的授权，其中 60 次在当天没有影响，任务中途才出现缺口。这些数字只描述合成样本，不能据此估计真实事故率。
- [复核队列研究](research/review_transfer/)单独使用 OpenML 4135 的 32,769 条历史申请。固定 3,276 个复核名额，提升树在等量训练对照组中比逻辑回归找到了更多历史未获批申请。训练集同时排除对应经理和资源的历史后，结果反转。[补充实验](research/representation_check/)分别考察了特征和模型的影响。历史未获批不能证明违规，队列排序也不参与工作台的审核判定。

`make verify` 核对仓库自带的研究结果，运行 pytest 和 Ruff。可选的 IAM 集成测试另需原始数据与本地索引。重新采集数据库证据或用第三方数据训练模型也需要单独准备环境。

[复现指南](project-docs/REPRODUCE.md) · [数据来源](project-docs/DATA_SOURCES.md) · [MIT 许可](LICENSE)
