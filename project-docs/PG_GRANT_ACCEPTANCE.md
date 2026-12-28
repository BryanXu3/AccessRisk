# PostgreSQL 授权验收

E101 的模拟申请收窄到华东订单查询六列后，下游数据库是否按这个范围开放？在 PostgreSQL 17.12 的隔离实验中，同一个六列授权可以返回华东 6 项、四区 24 项，也可以一行都看不到。撤掉直接角色后，继承组仍能读取两区共 6 项。核对结果需要同时看权限、行可见性和字段值。

本实验实际执行了数据库查询，人员、审批、角色、数据和变更均为本机合成。每个场景代表一个受控配置。10 个场景中的 7 个故意偏离预期，不能据此估计真实系统的错误率。

## 先固定验收依据

[岗位与字段清单](../src/accessrisk/enterprise_fixture.py#L12) 将订单进度核对限定在本区。E101 原有看板能力与本次新增订单查询分开核算。[验收入口](../src/accessrisk/pg_grant_acceptance.py#L36) 先重算原来的全区申请，再检查最小建议、收窄后新增项和正常审批演练的一条模拟回执。只有新增项恰好等于华东订单查询六列时才启动临时数据库。这里的 30 天来自审批任务，实验只核对每一步的即时数据库状态，未等待到期，也未实现自动撤权。

| 条件 | 固定值 |
| --- | --- |
| 人员与任务 | 合成 E101，华东，订单进度核对，30 天 |
| 建议角色与动作 | `orders` 对应 `order_lookup` |
| [独立批准的字段](../src/accessrisk/enterprise_fixture.py#L18) | `order_id` 订单号、`region` 客户大区、`phone` 收件手机尾号、`state` 履约状态、`case_status` 售后进度、`service` 服务名称 |
| 额外控制列 | `control_only` 仅存在于演练表，用于检测超范围读取 |
| 观察区域 | 华东、华南、西区、华北，每区恰有一条合成记录 |
| 批准状态 | 仅华东的六列可见，手机列应与事先约定的掩码值完全一致 |
| 撤销状态 | 四区均不可见，列读取权限和两条路径也须清除 |

[企业地图](../src/accessrisk/enterprise_catalog.json#L77) 中的 `order_masked` 是查询视图。这里用一张同名的**已投影合成表**模拟下游交付面，保留六个列名和一列对照。没有接入订单服务、复刻生产视图的执行者语义、读取业务明文或调用实际身份系统。

## 实验中的两条路径

[建表和建角 SQL](../scripts/verify_pg_grant_acceptance.py#L35) 由临时数据库的管理连接执行。实际查询每轮都重新以普通登录 `ga_reader` 连接，核对登录身份、非超级用户、非表所有者、无绕过行安全属性、行安全实际生效和常见写权限均未授予。三个业务角色都不能登录。

| 快照字段 | 实验关系 | 典型权限 |
| --- | --- | --- |
| `direct_path` | `ga_reader → ga_orders`，登录直接成为订单角色成员 | 六列和华东行策略。列权限授给角色。 |
| `group_path` | `ga_reader → ga_team → ga_relief`，通过组继承 | 大区、手机尾号、控制列，华东与华南行策略。 |

成员关系允许继承，关闭切换角色选项。读连接通过 `pg_auth_members` 核对直接边，使用 `pg_has_role` 的 `USAGE` 核对当前可使用的角色。见 [PostgreSQL 17 角色成员关系](https://www.postgresql.org/docs/17/role-membership.html)。

**两条路径可组合出额外能力。** 在 `inherited` 场景中，订单角色只为华东配置了六列，继承组只配置了两区三列。数据库会合并列读取权限，两个适用的宽松行策略按“或”合并。因此华南也能读取订单号等原先仅订单角色拥有的列。直接对两条路径各自的“列 × 区域”取并集只会得到 10 项，实际可见 14 项，相差 4 项。适用前提见 [行安全策略](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) 和 [GRANT 的列级权限规则](https://www.postgresql.org/docs/17/sql-grant.html)。

## 逐列、逐区测得的结果

每步执行 7 列 × 4 区共 28 次查询。其中八个批准状态合计期望 48 项，其余两个撤销状态期望 0 项。`residual` 和 `revoked` 分别对应只撤一条路径与完成撤销。[变更脚本第 68 至 97 行](../scripts/verify_pg_grant_acceptance.py#L68) 按下表顺序连续执行，所有配置只在单次实验的临时库内存在。

| 场景 | 受控变更 | 可见 | 成功 0 行 | 权限拒绝 | 多开 | 少开 | 掩码错误 | 验收 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `matched` | 六列和华东行策略 | 6 | 18 | 4 | 0 | 0 | 0 | 符合 |
| `missing_column` | 撤下服务名称列 | 5 | 15 | 8 | 0 | 1 | 0 | 缺列 |
| `wide_rows` | 恢复六列，行策略改为四区 | 24 | 0 | 4 | 18 | 0 | 0 | 超区 |
| `table_grant` | 恢复华东，改为整表读取 | 7 | 21 | 0 | 1 | 0 | 0 | 多列 |
| `inherited` | 恢复列授权，加入额外继承组 | 14 | 14 | 0 | 8 | 0 | 0 | 多列、超区 |
| `residual` | 要求全部撤销，实际只撤直接角色 | 6 | 6 | 16 | 6 | 0 | 0 | 残留 |
| `no_policy` | 移除组、恢复订单角色、删除所有行策略 | 0 | 24 | 4 | 0 | 6 | 0 | 缺行 |
| `bad_mask` | 恢复华东策略，尾码改成同形错误值 | 6 | 18 | 4 | 0 | 0 | 1 | 值错误 |
| `repaired` | 恢复约定尾码 | 6 | 18 | 4 | 0 | 0 | 0 | 符合 |
| `revoked` | 移除订单角色，组路径也已失效 | 0 | 0 | 28 | 0 | 0 | 0 | 符合 |
| 合计 | 10 组受控状态 | 74 | 134 | 72 | 33 | 7 | 1 | 3 组符合 |

核算关系为 74 + 134 + 72 = 280，实际可见数为 48 − 7 + 33 = 74。多开和少开按两个“区域 × 列”集合各自的差集计数，即使数量相同，区域换错也会同时产生两种偏差。掩码错误单独检查，只在实际可见的手机列上计数。一个格子对应一次特定查询，多次查询可以命中同一行。

## 为什么需要三种证据

1. **有效权限。** [读角色校验与探针](../scripts/verify_pg_grant_acceptance.py#L110) 比较 `has_table_privilege` 与七项 `has_column_privilege`。整表读取授权会使所有列读取检查均为真，仅授给特定列时表级检查仍可为假。见 [PostgreSQL 17 表 9.70](https://www.postgresql.org/docs/17/functions-info.html)。本实验只有 `table_grant` 的表级检查为真。
2. **实际查询。** [管理连接](../scripts/verify_pg_grant_acceptance.py#L100) 每轮先检查表结构和四区行数。随后 [28 条逐格查询](../scripts/verify_pg_grant_acceptance.py#L138) 都引用目标列，以 `region` 选择该区。只要一列可读，就要求区域列也可读，以免过滤条件自身缺权造成误判。用 [psql 的 SQLSTATE、ROW_COUNT](https://www.postgresql.org/docs/17/app-psql.html) 区分 `00000` 返回一行、`00000` 返回零行与 [权限不足 42501](https://www.postgresql.org/docs/17/errcodes-appendix.html)。其他错误、行数异常、状态不全、列权限与查询状态冲突均停止验收。在行安全开启且没有策略时，普通读角色看不到任何行，见 [默认拒绝规则](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)。
3. **投影值。** 手机列在库内比较四个星号和该区独立约定的合成四位尾码，只返回匹配状态。未见行时标为未观察，不能声称掩码正确。其他列只核对能否读取非空投影。这里没有验证上游脱敏函数对任意输入都正确，也没有检查其他表、视图、导出路径或历史长连接。

## 复算及隔离

在项目根目录运行离线测试即可核对静态结果，无需 Docker。测试中的 [手工预期矩阵](../tests/test_pg_grant_acceptance.py#L11) 逐格独立列出可见、过滤与拒绝，另外检查同数错区、无行但授权未撤、异常输出及中断清理。

```sh
.venv/bin/python -m pytest -q tests/test_pg_grant_acceptance.py
```

原生复算要求本机默认 Colima 已运行且已有 `accessrisk-v3-postgres` 镜像。脚本不启动 Colima，不拉取镜像，不开放端口。该镜像的项目定义见 [V3 PostgreSQL Dockerfile](../deploy/v3-postgres.Dockerfile)。

```sh
unset DOCKER_CONTEXT
export DOCKER_HOST="unix://$HOME/.colima/default/docker.sock"
.venv/bin/python scripts/verify_pg_grant_acceptance.py --check
```

[隔离运行器](../scripts/verify_pg_grant_acceptance.py#L155) 根据本地镜像 ID 启动唯一命名的临时容器。网络为 `none`，数据库数据目录使用内存文件系统，关闭 TCP 监听，读写仅经容器内 Unix 套接字。脚本交叉检查新容器回执、镜像 ID、网络及端口设置，只用本次回执的完整 ID 清理，随后按同一 ID 确认退出。查询不回传业务值。页面只保存实验条件、状态矩阵和计数，不写出原始数据库行、SQL 错误正文、会话或容器标识。

实测使用 PostgreSQL 17.12。两次独立启动的最终版实验分别执行 `--write-web` 和 `--check`，生成的 [页面快照](../web/grant-acceptance-data.js) 逐字节相同，长度 7,114 字节，SHA-256 为 `a8847dc31c10d2630ad51f46393a93d45e35cd92184a6abb6df8dcc520fc2fe9`。默认运行只输出统计与摘要，显式传入 `--write-web` 才更新快照。版本号也在校验范围内。

## 如果华东查单任务还在继续

原验收对 `residual` 和 `revoked` 的目标是清零。可以保持原记录不变，按[任务持续在岗](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/working~residual)重新算一次。继承组剩余的 6 项里只有 2 项符合在岗要求。正确的操作需要同时检查该补的 4 项和该撤的 4 项。

[独立的单组实验](../research/grant_reconciliation/database/README.md)用两个临时 PostgreSQL 17 实例先后复核上面的十种配置和另一组 1,024 种配置。后者每次只改一个区域或一列，提交后再让两条常驻读连接分别查询。1,425 组等量错位来自同一批观测与不同职责集合的组合，不能据此估计企业的误配比例。
