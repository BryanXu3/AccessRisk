# 人员、授权、活动与申请的 CSV 规范

这个入口允许更换合成员工、岗位任务、授权来源、功能使用记录和申请单。它沿用现有七个系统、十二个角色、十一个功能以及岗位和字段保护政策。每次运行独立构建员工目录，原有的 20 人演示和 5,000 人批量清单保持不变。

**只使用自行编排的合成代码。** 不要填写真实员工号、姓名、联系方式、业务内容或系统账号。程序只读入指定清单，输出本地复核意见。报告没有数字签名，也不能充当审批凭证或发放权限。

## 第一次运行

从项目根目录执行。先核对[内置样本报告](../examples/access-review/report.json)，再复制模板到新的临时目录。

```sh
.venv/bin/python scripts/rehearse_access.py --check
work="$(mktemp -d)"
cp -R examples/access-review/csv "$work/input"
.venv/bin/python scripts/rehearse_access.py --input "$work/input" --check
.venv/bin/python scripts/rehearse_access.py --input "$work/input" --output "$work/before.json"
printf '%s\n' "$work"
```

用浏览器打开本机的 `web/governance.html`，进入“自定义演练”，点击“导入本机报告”并选择刚生成的 `before.json`。也可以先看[在线预置样本](https://bryanxu3.github.io/AccessRisk/governance.html#intake)。命令行只显示总量、判断分布和文件摘要。每次导出都需要新的 `.json` 文件名，已有文件不会被覆盖。单独使用 `--check` 会核对内置样本的逐字节结果，结合 `--input` 时只校验并复算指定清单，两种检查均不创建或改写报告。

### 修改一条操作后比较

在复制出的 `input/activity.csv` 中找到以下行。

```csv
P004,denied,oms,order_export,east,5
```

把这一行的 `denied` 改为 `success`，保持其他内容不变。回到同一个终端窗口执行。

```sh
.venv/bin/python scripts/rehearse_access.py --input "$work/input" --output "$work/after.json"
```

打开 `after.json` 查看 R006。两份清单中，最近登录订单系统都是 1 天前。第一次只有失败的范围外导出尝试，建议先找到较小的替代角色。第二次有近期成功导出证据，建议先核实用途。成功记录不会自动扩大批准范围。

## 模板规则

四个固定文件都要保留首行表头和列顺序。文件支持 UTF-8、可选 BOM、LF 或 CRLF。数据单元格使用单行 ASCII 代码和规范十进制整数，空字段直接留空。不要插入空白行、公式、附加列或多行内容。每张表最多 128 KiB，每行最多 512 字节。仅接受普通文件，输入目录和四张表均不能为符号链接。

| 文件 | 数据行数 | 必填信息 |
| --- | ---: | --- |
| [people.csv](../examples/access-review/csv/people.csv) | 1–64 | 人员编号、部门、岗位、当前区域、批准任务、人事状态、任职天数 |
| [grants.csv](../examples/access-review/csv/grants.csv) | 0–512 | 人员、来源编号、直接或组授权、角色、区域范围、起止日 |
| [activity.csv](../examples/access-review/csv/activity.csv) | 0–2,048 | 人员、记录类别、系统、功能、区域、覆盖长度或距今天数 |
| [requests.csv](../examples/access-review/csv/requests.csv) | 1–32 | 单号、模式、人员、角色、范围、期限或待移除来源 |

### 人员和任务

人员 `P001` 至 `P999`、单号 `R001` 至 `R999` 各自唯一。部门和岗位用 `D01` 至 `D99`、`J01` 至 `J99`。岗位代码是分组标识，实际任务通过 `duty` 独立指定。每人一条人事记录、一个当前主任务。多任务和代班情形参见[批量盘点](GOVERNANCE_BATCH.md)。

`region` 取 `east`、`south`、`west`、`north`。状态可用 `active`、`moved`、`left`。离职人员必须使用 `ended`，其他人不能用它。任职天数 `tenure` 限 1 至 3,650。

| 任务代码 | 含义及当前任务期限 |
| --- | --- |
| `track`、`identity`、`summary` | 订单进度核对 30 天、联查客户与工单 30 天、经营概览 60 天 |
| `submit`、`verify`、`close`、`settle` | 付款录入 30 天、付款复核 7 天、年结备岗 45 天、差额核对 30 天 |
| `nation`、`outbound`、`recall`、`ended` | 四区抽检 7 天、联络清单交付 2 天、临时回拨 1 天、关系终止 0 天 |

### 授权来源

同一员工下的来源编号 `G001` 至 `G999` 不能重复，每人最多 16 条，包括已结束的来源。角色可来自 `direct` 或 `group`，不同来源可以同时提供相同权限。角色代码如下。

| 业务 | 可用角色 |
| --- | --- |
| 订单与客户 | `orders`、`contacts`、`board`、`service`、`order_admin`、`callback`、`customer_ops` |
| 结算、审计和旧报表 | `settle`、`maker`、`checker`、`audit`、`legacy` |

统一基准日是 **2026-12-13**。授权的 `start`、`end` 都是相对此日的偏移量，开始日包含，结束日排除。开始日从负的任职天数到 0，结束日须晚于开始日且不超过 365。结束日为 0 表示今天已失效。范围可选具体区域、`all` 或 `home`。后者始终解释为今天的人事区域，调岗前的旧来源要写原区域。

### 活动、登录与证据覆盖

| kind | action 和 region | days |
| --- | --- | --- |
| `coverage` | 两列留空 | 按人员和系统申报操作日志覆盖长度，0 至 400 且不超过任职天数 |
| `login` | 两列留空 | 同一系统最近一次成功登录距今天数，独立于操作覆盖 |
| `success`、`denied` | 填具体功能及一个区域 | 操作距今天数，必须小于该系统的覆盖长度 |

同一员工、系统最多各一条覆盖声明和最近登录。缺少覆盖声明按 0 天处理。覆盖 20 天只接受 0 至 19 天前的操作。登录及操作的年龄均在 0 至 399 之间且小于任职天数。覆盖声明可以放在对应操作之后。没有操作记录时，日志缺失和有完整日志但未使用会产生不同结论。

| 系统 | 可记录的功能 |
| --- | --- |
| `oms` | `order_lookup`、`order_export` |
| `crm` | `phone_plain`、`contact_masked`、`contact_export` |
| `bi` | `order_summary` |
| `finance` | `cash_reconcile`、`pay_submit`、`pay_approve` |
| `audit`、`legacy` | 分别使用 `audit_view`、`legacy_export` |
| `dwh` | 当前目录只有中间处理资产，仅可申报覆盖和登录 |

操作按人员、日期、功能、区域和结果去重，相同组合只接受一行。成功操作必须有一条当日有效、覆盖该功能和区域的来源，必要时补录已到期的历史来源。拒绝不要求持有权限。操作日志越窗会报错。没有当前来源或发生在当前连续授权段之前的历史操作计入 `unlinked`，不计入当前使用。登录不能替代操作。默认观察期为 90 天，年结备岗为 365 天。

### 申请与存量复核

- `request` 填 1 至 4 个不重复的角色，多个角色用竖线分隔。范围取 `home`、`all` 或具体地区。期限为 1 至 365 天，`remove` 留空。
- `inventory` 将角色留空，范围填 `home`，期限填 0。用 `remove` 选取本人 1 至 4 条当前有效的来源，多个来源用竖线分隔。实际撤回范围按所选来源的授权区域计算。
- 所有单据都从同一份当前清单独立复算。上一张申请不会修改下一张申请的授权状态。没有申请单的员工仍计入清单总量。

## 内置反例与报告口径

| 单号 | 验证点 |
| --- | --- |
| R001、R002 | 全区订单管理改为本区只读，超出任务上限的新增权限原子由 51 个降至 0 个 |
| R003、R004 | 一个综合角色会附带 3 个多余原子，两个窄角色组合可以满足任务且没有多余原子 |
| R005 | 移除个人来源后还有组授权 G020 覆盖 6 项，任务期后去重覆盖从 540 降为 360 项天，核查独立期限依据 |
| R006、R007 | 失败尝试不算成功。仅覆盖 20 天的系统不能证明功能已闲置 90 天 |
| R008、R009 | 同区付款经办与复核冲突，离职员工仍有来源 |
| R010、R011 | 年结低频例外，以及调岗后的旧区授权和新区必需来源 |

## 练习分期与交接

打开[第二份样本](https://bryanxu3.github.io/AccessRisk/governance.html#intake/handover)，或在第一份预置清单上点“练习分期与交接”。这份报告另有 6 名合成员工、10 张复核单。ID 和统计不与第一份合并。每对问题及预期数字见[分期与交接说明](GOVERNANCE.md#存量盘点与交接顺序)。

```sh
work="$(mktemp -d)"
cp -R examples/access-review/handover "$work/input"
.venv/bin/python scripts/rehearse_access.py --input "$work/input" --output "$work/first.json"
printf '%s\n' "$work"
```

在副本 `input/grants.csv` 中仅把 P101 现有订单角色的截止日从 `7` 改为 `10`。运行 `.venv/bin/python scripts/rehearse_access.py --input "$work/input" --output "$work/next.json"` 并分别导入两份报告。R101 的客户核对仍从今天开始，订单查询延后三天再接上。分期项天数从 258 下降到 240，立即给齐首选范围的对照始终为 300。再查华北，比较 R102、R103、R104。

`facts.schedule` 只解释首选方案。`lines` 按角色与区域列出开通偏移、时长和字段操作数。`periods` 按覆盖情况分段，`start` 和 `end` 是相对演练基准日的偏移，右端不含。`held` 和 `supplement` 之和应等于当日所需项数。`overlap` 另算先加后撤时的互斥。没有需补角色或前置核查未通过时，本字段可为空。下一步由审批人核实人员和时间，页面不下发任务。

## 角色与期限

[第三组样本](https://bryanxu3.github.io/AccessRisk/governance.html#intake/boundary)单独编号，共 3 人、8 单。首屏打开本组的 R005。切换样本时注意同一编号对应不同输入。

| 单号 | 如何判断 |
| --- | --- |
| R001 至 R003 | 付款复核误申经办，补发会产生同区互斥。换成复核再审。两项一起申请已冲突，只申复核仍需敏感复审。 |
| R004 | 备岗原本缺 4 项，试撤还会让 6 项提前中断。核对两组具体字段与日期。 |
| R005 与 R006 | 回拨任务 1 天。撤短留长，6 项继续 364 天，计 2,184 项天。撤长留短，今天仍能工作，任务结束后为 0。 |
| R007 与 R008 | 申请 1 天已有覆盖，先核对长路径的依据。申请 365 天还会超期，原有授权不能证明本单合理。 |

```sh
work="$(mktemp -d)"
cp -R examples/access-review/boundary "$work/input"
.venv/bin/python scripts/rehearse_access.py --input "$work/input" --output "$work/boundary.json"
.venv/bin/python -BO scripts/verify_review_terms.py
```

`facts.fill_conflict` 列出保留申请再补齐所需才会引入的职责冲突。`facts.term.before` 和 `retained` 分别统计试撤前和试撤后仍存在的原有路径。只看当日有效、与本次选择相交且超过任务期限的部分。按操作、字段、区域取最长延续天数，再求和得到 `item_days`。来源保留在 `paths`，不能把同一项重复计算。387 例逐日复核覆盖主目录、三组四表和额外的日期与区域变化。只验证合成目录内的计算一致性。

## 报告如何核对

新报告使用 `access-review/4`，以 UTF-8 标准 JSON 保存，小于 1 MiB。每张单的 `selected_areas` 是本次操作涉及的实际数据区域。开通时由申请范围展开，试撤时取选中来源覆盖区域的并集。浏览器从授权明细独立推导并核对。缺少这个字段、顺序与内容不一致或和权限清单不符时，停止展示该报告。

以 R011 为例。P009 的人事常驻地为华南，存量单的 `scope=home` 固定用作输入占位。实际选中 G001 的华东订单管理，`selected_areas` 为 `["east"]`，包括 15 项。G002 的华南订单查询 6 项没有被撤。把副本中的 `remove` 改为 `G001|G002` 再生成，可看到两个区域共 21 项。逐项查看 `sets.selected`，不要把每个功能与两个区域重新做笛卡尔积。

浏览器只接受 `access-review/4`。旧报告缺少补发冲突与期限明细，请用同版脚本从原有四张表重算并指定新的输出文件名。只改版本号不能通过校验。

报告过大时拆分申请单，保留人员、来源和活动三张表。人员和来源只保留校验过的合成编号与枚举，活动仅提供当前功能与地区的汇总，不包含逐条历史事件。一个权限原子表示一个动作、字段、区域组合。各项 `counts` 等于对应 `sets` 中的字段数量之和。

`.venv/bin/python scripts/build_intake_view.py --check` 分别从三组四表复算报告，核对 JSON 与离线视图。`--build` 会刷新三份内置报告和配套数据。自备样本使用 `--input` 和 `--output`，以免改写演示材料。

`totals` 按原清单汇总，`decisions` 按单号统计。一个人有多张单时，请勿重复累计该人的活动数。`input_sha256` 绑定输入文件内容，行顺序和换行变化也会改变摘要。`catalog_sha256` 与 `policy_revision` 可用于核对页面装载的目录与保护要求。摘要不能证明报告来自授权签发人。查看评估逻辑可参阅[导入模块](../src/accessrisk/review_intake.py)、[原复核引擎](../src/accessrisk/governance.py)和[专项测试](../tests/test_review_intake.py)。
