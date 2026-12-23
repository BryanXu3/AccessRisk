// 由 scripts/learn_drift.py --write-web 生成。
window.DRIFT_LAB = {
  "case": "finance-drift",
  "format": "accessrisk-drift-lab/v1",
  "scenarios": [
    {
      "change": "按原样重放 PostgreSQL 与 IAM 归档，比较两次研判。",
      "id": "native",
      "origin": "原生归档",
      "revisions": [
        {
          "classification": "alignment_unknown",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 3,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 2792,
          "membership_through_ms": -2602,
          "reason": "IAM 或目录覆盖未到访问时点。",
          "revision": 1
        },
        {
          "classification": "permission_drift",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1,
            "withdrawal": 1
          },
          "iam_authorization": "no_path",
          "known_ms": 4866,
          "membership_through_ms": 2792,
          "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
          "revision": 2
        }
      ],
      "timeline": {
        "clock_uncertainty_ms": 150,
        "grant_ms": -4936,
        "read_ms": 0,
        "restore_ms": 720,
        "withdrawal_ms": -507
      },
      "title": "原始记录"
    },
    {
      "change": "将撤权移到读取之后，保留原有查询、恢复授权和窗口。",
      "id": "before-revoke",
      "origin": "教学改写",
      "revisions": [
        {
          "classification": "alignment_unknown",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 3,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 2792,
          "membership_through_ms": -2602,
          "reason": "IAM 或目录覆盖未到访问时点。",
          "revision": 1
        },
        {
          "classification": "aligned_access",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 3,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1
          },
          "iam_authorization": "allowed",
          "known_ms": 4866,
          "membership_through_ms": 2792,
          "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
          "revision": 2
        }
      ],
      "timeline": {
        "clock_uncertainty_ms": 150,
        "grant_ms": -4936,
        "read_ms": 0,
        "restore_ms": 720,
        "withdrawal_ms": 360
      },
      "title": "读取在撤权之前"
    },
    {
      "change": "移除恢复后的成员关系覆盖水位，保留已归档的撤权事件。",
      "id": "coverage-gap",
      "origin": "教学改写",
      "revisions": [
        {
          "classification": "alignment_unknown",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 3,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 2792,
          "membership_through_ms": -2602,
          "reason": "IAM 或目录覆盖未到访问时点。",
          "revision": 1
        },
        {
          "classification": "alignment_unknown",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1,
            "withdrawal": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 4866,
          "membership_through_ms": -2602,
          "reason": "IAM 或目录覆盖未到访问时点。",
          "revision": 2
        }
      ],
      "timeline": {
        "clock_uncertainty_ms": 150,
        "grant_ms": -4936,
        "read_ms": 0,
        "restore_ms": 720,
        "withdrawal_ms": -507
      },
      "title": "IAM 覆盖不足"
    },
    {
      "change": "移除本次请求的应用回执，保留数据库审计和独立权限探针。",
      "id": "no-receipt",
      "origin": "教学改写",
      "revisions": [
        {
          "classification": "alignment_unknown",
          "db_outcome": "unknown",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 3,
            "coverage": 3,
            "privilege_probe": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 2792,
          "membership_through_ms": -2602,
          "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
          "revision": 1
        },
        {
          "classification": "alignment_unknown",
          "db_outcome": "unknown",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "coverage": 3,
            "privilege_probe": 1,
            "withdrawal": 1
          },
          "iam_authorization": "no_path",
          "known_ms": 4866,
          "membership_through_ms": 2792,
          "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
          "revision": 2
        }
      ],
      "timeline": {
        "clock_uncertainty_ms": 150,
        "grant_ms": -4936,
        "read_ms": 0,
        "restore_ms": 720,
        "withdrawal_ms": -507
      },
      "title": "缺少应用回执"
    },
    {
      "change": "增加用户到原角色的直接授予，资产许可沿用原始目录关系。",
      "id": "alternate-path",
      "origin": "教学改写",
      "revisions": [
        {
          "classification": "alignment_unknown",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 2,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 2792,
          "membership_through_ms": -2602,
          "reason": "IAM 或目录覆盖未到访问时点。",
          "revision": 1
        },
        {
          "classification": "aligned_access",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 2,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1,
            "withdrawal": 1
          },
          "iam_authorization": "allowed",
          "known_ms": 4866,
          "membership_through_ms": 2792,
          "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
          "revision": 2
        }
      ],
      "timeline": {
        "clock_uncertainty_ms": 150,
        "grant_ms": -4936,
        "read_ms": 0,
        "restore_ms": 720,
        "withdrawal_ms": -507
      },
      "title": "仍有替代授权"
    },
    {
      "change": "将时钟不确定性扩大到足以覆盖读取与撤权之间的间隔。",
      "id": "clock-uncertain",
      "origin": "教学改写",
      "revisions": [
        {
          "classification": "alignment_unknown",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "authorization_path": 3,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 2792,
          "membership_through_ms": -2602,
          "reason": "IAM 或目录覆盖未到访问时点。",
          "revision": 1
        },
        {
          "classification": "alignment_unknown",
          "db_outcome": "read",
          "db_permission": "allowed",
          "evidence": {
            "audit": 1,
            "coverage": 3,
            "privilege_probe": 1,
            "request_receipt": 1,
            "withdrawal": 1
          },
          "iam_authorization": "unknown",
          "known_ms": 4866,
          "membership_through_ms": 2792,
          "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
          "revision": 2
        }
      ],
      "timeline": {
        "clock_uncertainty_ms": 507,
        "grant_ms": -4936,
        "read_ms": 0,
        "restore_ms": 720,
        "withdrawal_ms": -507
      },
      "title": "时钟先后不明"
    }
  ],
  "scope_study": [
    {
      "change": "读取前 60 ms，另一名员工加入同一财务组。读取者与原授权记录保持不变。",
      "early": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "id": "other-user",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "permission_drift",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "lesson": "从读取者出发到不了这条新边的起点。排除它后仍须等成员水位补齐。",
      "title": "另一位员工入组"
    },
    {
      "change": "读取前 60 ms，读取者得到一个只通往其他资产的角色。",
      "early": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "id": "other-asset",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "permission_drift",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "lesson": "起点与员工匹配，终点却无法到达目标表。只按员工筛选仍会误留这条变更。",
      "title": "同一员工的其他资产"
    },
    {
      "change": "把原撤权从读取前 507 ms 移到前 150 ms。撤权仍在第二次取证前才到达。",
      "early": {
        "covered": false,
        "nearby": 0,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "id": "direct",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 1,
        "tenant": "alignment_unknown"
      },
      "lesson": "撤权位于可能的授权链上，且正好命中容差端点。即使撤销后路径已断，也要保留未知。",
      "title": "撤权恰在容差边界"
    },
    {
      "change": "读取者另有两层组关系。读取前 60 ms，内层组被授予可以访问财务表的角色。",
      "early": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 1,
        "tenant": "alignment_unknown"
      },
      "id": "nested",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 1,
        "tenant": "alignment_unknown"
      },
      "lesson": "这条变更不直接写员工编号，但沿嵌套组能到达。只匹配变更的直接主体会漏掉它。",
      "title": "嵌套组取得角色"
    },
    {
      "change": "另一名员工在读取前 60 ms 入组，记录到补证截止时才可见。",
      "early": {
        "covered": false,
        "nearby": 0,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "id": "late",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "permission_drift",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "lesson": "第一次两边都不能使用未来记录。第二次才会计入临近变更，再判断其与读取者的关系。",
      "title": "无关变更晚到"
    },
    {
      "change": "沿用另一位员工入组的改写，同时移除本次查询的应用回执。",
      "early": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "id": "missing-receipt",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "lesson": "排除无关身份变化无法补出数据库读取证据。两种策略都不能确认结果。",
      "title": "缺回执再加无关变更"
    },
    {
      "change": "读取者另有持续有效的直授角色。读取前 60 ms，另一名员工入组。",
      "early": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "id": "alternate",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "aligned_access",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "lesson": "移除无关时钟干扰后，实际回放仍能找到有效直授路径，判定授权一致。",
      "title": "另有直授角色"
    },
    {
      "change": "另一位员工入组。将成员变更覆盖水位改为读取后 149 ms，时钟容差为 150 ms。",
      "early": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "id": "band-gap",
      "late": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 0,
        "tenant": "alignment_unknown"
      },
      "lesson": "已覆盖读取时点，但还缺窗口末尾 1 ms。后台保留原判，避免晚到的关联边改变判断。",
      "title": "覆盖还差一毫秒"
    },
    {
      "change": "员工在读取前 507 ms 已退组。读取前 60 ms，原组的角色授权被撤销。",
      "early": {
        "covered": false,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 1,
        "tenant": "alignment_unknown"
      },
      "id": "dormant",
      "late": {
        "covered": true,
        "nearby": 1,
        "path": "alignment_unknown",
        "relevant": 1,
        "tenant": "alignment_unknown"
      },
      "lesson": "候选图保留已失效的历史连接。即便变化未必影响本次访问，仍可能保守弃答。",
      "title": "已断开的历史组路径"
    }
  ],
  "sensitivity": [
    {
      "band_ms": 0,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 149,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 150,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 151,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 506,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -507,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 0,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -151,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 149,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -151,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 150,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -151,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -151,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -151,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -151,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 0,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -150,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 149,
      "final": "permission_drift",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -150,
      "outcome": "read",
      "reason": "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
      "receipt": true
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 0,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 150,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 149,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 150,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 0,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 151,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 149,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 151,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 150,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 151,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 151,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 151,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 151,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 0,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 149,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 150,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 151,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 506,
      "final": "aligned_access",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "read",
      "reason": "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。",
      "receipt": true
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 507,
      "outcome": "read",
      "reason": "授权变更与查询距离过近，现有时钟证据无法确定先后。",
      "receipt": true
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "no_path",
      "offset_ms": -150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": -150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 0,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 150,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 151,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 0,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 149,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 150,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 151,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 506,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "allowed",
      "offset_ms": 507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    },
    {
      "band_ms": 507,
      "final": "alignment_unknown",
      "first": "alignment_unknown",
      "iam": "unknown",
      "offset_ms": 507,
      "outcome": "unknown",
      "reason": "数据库审计、应用回执与权限探针需要齐备且一致。",
      "receipt": false
    }
  ]
};
