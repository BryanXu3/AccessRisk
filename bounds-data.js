// 由 scripts/study_bounds.py --write-web 生成。
window.AUTHORIZATION_BOUNDS = {
  "band_ms": 150,
  "case": "finance-drift",
  "coverage_study": {
    "conditions": 30,
    "rows": [
      {
        "bounds": 0,
        "exact": 0,
        "id": "native",
        "level": -1,
        "path": 0,
        "tenant": 0
      },
      {
        "bounds": 0,
        "exact": 0,
        "id": "native",
        "level": 0,
        "path": 3,
        "tenant": 3
      },
      {
        "bounds": 0,
        "exact": 0,
        "id": "native",
        "level": 149,
        "path": 3,
        "tenant": 3
      },
      {
        "bounds": 3,
        "exact": 3,
        "id": "native",
        "level": 150,
        "path": 3,
        "tenant": 3
      },
      {
        "bounds": 0,
        "exact": 0,
        "id": "native",
        "level": "conflict",
        "path": 0,
        "tenant": 0
      },
      {
        "bounds": 0,
        "exact": 0,
        "id": "other-user",
        "level": -1,
        "path": 0,
        "tenant": 0
      },
      {
        "bounds": 0,
        "exact": 0,
        "id": "other-user",
        "level": 0,
        "path": 0,
        "tenant": 0
      },
      {
        "bounds": 0,
        "exact": 0,
        "id": "other-user",
        "level": 149,
        "path": 0,
        "tenant": 0
      },
      {
        "bounds": 3,
        "exact": 3,
        "id": "other-user",
        "level": 150,
        "path": 3,
        "tenant": 0
      },
      {
        "bounds": 0,
        "exact": 0,
        "id": "other-user",
        "level": "conflict",
        "path": 0,
        "tenant": 0
      }
    ],
    "sources": [
      "membership",
      "assigned",
      "permits"
    ]
  },
  "format": "accessrisk-authorization-bounds/v1",
  "oracle": {
    "allowed": 242,
    "ambiguous": 1598,
    "determinate": 1402,
    "no_path": 1160,
    "queries": 3000,
    "rows": [
      {
        "avoidable_unknown": 1310,
        "decided": 92,
        "id": "tenant",
        "title": "租户范围",
        "unknown": 2908,
        "wrong": 0
      },
      {
        "avoidable_unknown": 1221,
        "decided": 181,
        "id": "path",
        "title": "候选路径",
        "unknown": 2819,
        "wrong": 0
      },
      {
        "avoidable_unknown": 26,
        "decided": 1376,
        "id": "bounds",
        "title": "授权上下界",
        "unknown": 1624,
        "wrong": 0
      },
      {
        "avoidable_unknown": 0,
        "decided": 1402,
        "id": "exact",
        "title": "共同时钟复核",
        "unknown": 1598,
        "wrong": 0
      }
    ],
    "split_clock": {
      "ambiguous": 1620,
      "determinate": 1380,
      "queries": 3000,
      "worlds": 51492,
      "wrong_bounds": 0,
      "wrong_if_shared": 22
    },
    "worlds": 107428
  },
  "scenarios": [
    {
      "band_ms": 150,
      "change": "读取前 507 ms 退组，读取后 720 ms 再次入组。两条记录到补证时才可见。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "native",
      "late": {
        "bounds": "permission_drift",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "permission_drift",
        "exact_iam": "no_path",
        "explanation": "把所有可能存在的边放在一起，员工仍无法到达资产。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          }
        ],
        "iam": "no_path",
        "known_ms": 4866,
        "may_edges": 2,
        "may_path": [],
        "missing_sources": [],
        "must_edges": 2,
        "must_path": [],
        "nearby": 0,
        "path": "permission_drift",
        "reason": "disconnected",
        "relevant": 0,
        "slices": [
          {
            "iam": "no_path",
            "may_path": [],
            "must_path": [],
            "offset_ms": null
          }
        ],
        "tenant": "permission_drift",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 0
      },
      "lesson": "恢复发生在窗口之外。初看缺水位，补证后可以排除全部授权路径。",
      "origin": "原生归档",
      "title": "原始退组"
    },
    {
      "band_ms": 150,
      "change": "另一名员工在读取前 60 ms 加入同一组。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "other-user",
      "late": {
        "bounds": "permission_drift",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "permission_drift",
        "exact_iam": "no_path",
        "explanation": "把所有可能存在的边放在一起，员工仍无法到达资产。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工 2",
            "state": "may"
          }
        ],
        "iam": "no_path",
        "known_ms": 4866,
        "may_edges": 3,
        "may_path": [],
        "missing_sources": [],
        "must_edges": 2,
        "must_path": [],
        "nearby": 1,
        "path": "permission_drift",
        "reason": "disconnected",
        "relevant": 0,
        "slices": [
          {
            "iam": "no_path",
            "may_path": [],
            "must_path": [],
            "offset_ms": -60
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 1
      },
      "lesson": "租户级规则遇到变更就暂缓。沿读取者的候选路径筛选，已经可以排除这次变更。",
      "origin": "受控改写",
      "title": "旁人入组"
    },
    {
      "band_ms": 150,
      "change": "维持原始退组，再于读取前 60 ms 撤销该组的角色。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "dormant",
      "late": {
        "bounds": "permission_drift",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "permission_drift",
        "exact_iam": "no_path",
        "explanation": "把所有可能存在的边放在一起，员工仍无法到达资产。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "may"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          }
        ],
        "iam": "no_path",
        "known_ms": 4866,
        "may_edges": 2,
        "may_path": [],
        "missing_sources": [],
        "must_edges": 1,
        "must_path": [],
        "nearby": 1,
        "path": "alignment_unknown",
        "reason": "disconnected",
        "relevant": 1,
        "slices": [
          {
            "iam": "no_path",
            "may_path": [],
            "must_path": [],
            "offset_ms": -60
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 1
      },
      "lesson": "历史图仍记得入组关系。整个窗口内员工都已离组，角色是否撤销不再影响这次读取。",
      "origin": "受控改写",
      "title": "失效的组关系"
    },
    {
      "band_ms": 150,
      "change": "将退组移至读取前 60 ms，同时保留读取前 1 秒生效的直授角色。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "alternate",
      "late": {
        "bounds": "aligned_access",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "aligned_access",
        "exact_iam": "allowed",
        "explanation": "必然存在的边已经连通员工与资产，整个窗口都有一条稳定路径。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "may"
          },
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "员工",
            "state": "must"
          }
        ],
        "iam": "allowed",
        "known_ms": 4866,
        "may_edges": 4,
        "may_path": [
          "员工",
          "角色 1",
          "资产"
        ],
        "missing_sources": [],
        "must_edges": 3,
        "must_path": [
          "员工",
          "角色 1",
          "资产"
        ],
        "nearby": 1,
        "path": "alignment_unknown",
        "reason": "stable_path",
        "relevant": 1,
        "slices": [
          {
            "iam": "allowed",
            "may_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "must_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "offset_ms": -60
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 1
      },
      "lesson": "退组能改变组路径。员工通过直授角色仍能稳定到达资产。",
      "origin": "受控改写",
      "title": "有效直授仍在"
    },
    {
      "band_ms": 150,
      "change": "在读取前 1 秒直接授予角色，读取同刻再次授予同一角色。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "redundant",
      "late": {
        "bounds": "aligned_access",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "aligned_access",
        "exact_iam": "allowed",
        "explanation": "必然存在的边已经连通员工与资产，整个窗口都有一条稳定路径。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          },
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "员工",
            "state": "must"
          }
        ],
        "iam": "allowed",
        "known_ms": 4866,
        "may_edges": 3,
        "may_path": [
          "员工",
          "角色 1",
          "资产"
        ],
        "missing_sources": [],
        "must_edges": 3,
        "must_path": [
          "员工",
          "角色 1",
          "资产"
        ],
        "nearby": 1,
        "path": "alignment_unknown",
        "reason": "stable_path",
        "relevant": 1,
        "slices": [
          {
            "iam": "allowed",
            "may_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "must_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "offset_ms": 0
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 0
      },
      "lesson": "同一关系重复写入生效状态，先后顺序不会改变已有授权。",
      "origin": "受控改写",
      "title": "反复授予同一角色"
    },
    {
      "band_ms": 150,
      "change": "把原始退组移到读取前 150 ms，正好在窗口左端点。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "boundary",
      "late": {
        "bounds": "alignment_unknown",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "只有可能边构成的上界图连通，单凭上下界无法确定授权。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "may"
          }
        ],
        "iam": "unknown",
        "known_ms": 4866,
        "may_edges": 3,
        "may_path": [
          "员工",
          "组 1",
          "角色 1",
          "资产"
        ],
        "missing_sources": [],
        "must_edges": 2,
        "must_path": [],
        "nearby": 1,
        "path": "alignment_unknown",
        "reason": "uncertain_path",
        "relevant": 1,
        "slices": [
          {
            "iam": "unknown",
            "may_path": [
              "员工",
              "组 1",
              "角色 1",
              "资产"
            ],
            "must_path": [],
            "offset_ms": -150
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 1
      },
      "lesson": "读取与退组可以同刻。两个先后顺序都成立，无法确定读取时能否经组访问。",
      "origin": "受控改写",
      "title": "撤权恰在窗口端点"
    },
    {
      "band_ms": 150,
      "change": "另加两层组关系，最内层组在读取前 60 ms 取得角色。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "nested",
      "late": {
        "bounds": "alignment_unknown",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "只有可能边构成的上界图连通，单凭上下界无法确定授权。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 2",
            "state": "may"
          },
          {
            "dst": "组 2",
            "source": "membership",
            "src": "组 3",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          },
          {
            "dst": "组 3",
            "source": "membership",
            "src": "员工",
            "state": "must"
          }
        ],
        "iam": "unknown",
        "known_ms": 4866,
        "may_edges": 5,
        "may_path": [
          "员工",
          "组 3",
          "组 2",
          "角色 1",
          "资产"
        ],
        "missing_sources": [],
        "must_edges": 4,
        "must_path": [],
        "nearby": 1,
        "path": "alignment_unknown",
        "reason": "uncertain_path",
        "relevant": 1,
        "slices": [
          {
            "iam": "unknown",
            "may_path": [
              "员工",
              "组 3",
              "组 2",
              "角色 1",
              "资产"
            ],
            "must_path": [],
            "offset_ms": -60
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 1
      },
      "lesson": "上界图能经两层组到达资产，读取也可能早于授予，仍须保留未知。",
      "origin": "受控改写",
      "title": "嵌套组临时获权"
    },
    {
      "band_ms": 150,
      "change": "读取前 200 ms 同时记录直接授予和撤销同一角色。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "tie",
      "late": {
        "bounds": "alignment_unknown",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "只有可能边构成的上界图连通，单凭上下界无法确定授权。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          },
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "员工",
            "state": "may"
          }
        ],
        "iam": "unknown",
        "known_ms": 4866,
        "may_edges": 3,
        "may_path": [
          "员工",
          "角色 1",
          "资产"
        ],
        "missing_sources": [],
        "must_edges": 2,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "uncertain_path",
        "relevant": 0,
        "slices": [
          {
            "iam": "unknown",
            "may_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "must_path": [],
            "offset_ms": null
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 1
      },
      "lesson": "冲突早于窗口，最后一次写入仍有两种可能。证据编号无法证明先后。",
      "origin": "受控改写",
      "title": "同刻增删冲突"
    },
    {
      "band_ms": 150,
      "change": "读取前 60 ms 开始直授，读取后 60 ms 才退组。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "handoff",
      "late": {
        "bounds": "alignment_unknown",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "aligned_access",
        "exact_iam": "allowed",
        "explanation": "只有可能边构成的上界图连通，单凭上下界无法确定授权。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "may"
          },
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "员工",
            "state": "may"
          }
        ],
        "iam": "unknown",
        "known_ms": 4866,
        "may_edges": 4,
        "may_path": [
          "员工",
          "角色 1",
          "资产"
        ],
        "missing_sources": [],
        "must_edges": 2,
        "must_path": [],
        "nearby": 2,
        "path": "alignment_unknown",
        "reason": "uncertain_path",
        "relevant": 2,
        "slices": [
          {
            "iam": "allowed",
            "may_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "must_path": [
              "员工",
              "组 1",
              "角色 1",
              "资产"
            ],
            "offset_ms": -60
          },
          {
            "iam": "allowed",
            "may_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "must_path": [
              "员工",
              "角色 1",
              "资产"
            ],
            "offset_ms": 60
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 2
      },
      "lesson": "没有一条路径贯穿全窗。若两次变更共用时钟，直授一定先接上，每种先后都有授权。",
      "origin": "受控改写",
      "title": "两条路径交接"
    },
    {
      "band_ms": 150,
      "change": "在原始退组后，组角色于读取前 60 ms 撤销，员工于读取后 60 ms 重新入组。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "disjoint",
      "late": {
        "bounds": "alignment_unknown",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "permission_drift",
        "exact_iam": "no_path",
        "explanation": "只有可能边构成的上界图连通，单凭上下界无法确定授权。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "may"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "may"
          }
        ],
        "iam": "unknown",
        "known_ms": 4866,
        "may_edges": 3,
        "may_path": [
          "员工",
          "组 1",
          "角色 1",
          "资产"
        ],
        "missing_sources": [],
        "must_edges": 1,
        "must_path": [],
        "nearby": 2,
        "path": "alignment_unknown",
        "reason": "uncertain_path",
        "relevant": 2,
        "slices": [
          {
            "iam": "no_path",
            "may_path": [],
            "must_path": [],
            "offset_ms": -60
          },
          {
            "iam": "no_path",
            "may_path": [],
            "must_path": [],
            "offset_ms": 60
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 2
      },
      "lesson": "把两段边合起来看似连通。若两次变更共用时钟，没有一个时刻能同时走通两段。",
      "origin": "受控改写",
      "title": "前后错开的两段"
    },
    {
      "band_ms": 150,
      "change": "读取前 60 ms 直接授予角色，受信任的目录在读取前 20 ms 已撤销该角色对资产的许可。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "catalog",
      "late": {
        "bounds": "permission_drift",
        "covered": true,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "permission_drift",
        "exact_iam": "no_path",
        "explanation": "把所有可能存在的边放在一起，员工仍无法到达资产。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "absent"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          },
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "员工",
            "state": "may"
          }
        ],
        "iam": "no_path",
        "known_ms": 4866,
        "may_edges": 2,
        "may_path": [],
        "missing_sources": [],
        "must_edges": 1,
        "must_path": [],
        "nearby": 1,
        "path": "alignment_unknown",
        "reason": "disconnected",
        "relevant": 1,
        "slices": [
          {
            "iam": "no_path",
            "may_path": [],
            "must_path": [],
            "offset_ms": -60
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 1
      },
      "lesson": "目录沿用数据库时间。即使员工已获角色，读取时角色也没有这项资产许可。",
      "origin": "受控改写",
      "title": "目录许可已撤销"
    },
    {
      "band_ms": 150,
      "change": "只把补证后的成员关系水位降至读取后 149 ms，未加入其他变更。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "coverage",
      "late": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "read",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "三类关系的可见水位尚未全部覆盖窗口右端点。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 4866,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "permission_drift",
        "reason": "coverage_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "permission_drift",
        "through_ms": {
          "assigned": 2792,
          "membership": 149,
          "permits": 2792
        },
        "uncertain_edges": 0
      },
      "lesson": "V3 没看到临近变更时只要求覆盖读取。新方法始终要求覆盖完整窗口，不能排除缺失的最后 1 ms。",
      "origin": "受控改写",
      "title": "覆盖差一毫秒"
    },
    {
      "band_ms": 150,
      "change": "只移除这次读取的应用回执，保留数据库审计、权限探针与 IAM 记录。",
      "early": {
        "bounds": "alignment_unknown",
        "covered": false,
        "db_outcome": "unknown",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "unknown",
        "explanation": "数据库审计、应用回执与权限探针需要齐备且一致。",
        "frontier": [],
        "iam": "unknown",
        "known_ms": 2792,
        "may_edges": 0,
        "may_path": [],
        "missing_sources": [
          "membership",
          "assigned",
          "permits"
        ],
        "must_edges": 0,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "database_gap",
        "relevant": 0,
        "slices": [],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": -2602,
          "membership": -2602,
          "permits": -2602
        },
        "uncertain_edges": 0
      },
      "id": "receipt",
      "late": {
        "bounds": "alignment_unknown",
        "covered": true,
        "db_outcome": "unknown",
        "db_permission": "allowed",
        "exact": "alignment_unknown",
        "exact_iam": "no_path",
        "explanation": "数据库审计、应用回执与权限探针需要齐备且一致。",
        "frontier": [
          {
            "dst": "角色 1",
            "source": "assigned",
            "src": "组 1",
            "state": "must"
          },
          {
            "dst": "资产",
            "source": "permits",
            "src": "角色 1",
            "state": "must"
          },
          {
            "dst": "组 1",
            "source": "membership",
            "src": "员工",
            "state": "absent"
          }
        ],
        "iam": "no_path",
        "known_ms": 4866,
        "may_edges": 2,
        "may_path": [],
        "missing_sources": [],
        "must_edges": 2,
        "must_path": [],
        "nearby": 0,
        "path": "alignment_unknown",
        "reason": "database_gap",
        "relevant": 0,
        "slices": [
          {
            "iam": "no_path",
            "may_path": [],
            "must_path": [],
            "offset_ms": null
          }
        ],
        "tenant": "alignment_unknown",
        "through_ms": {
          "assigned": 2792,
          "membership": 2792,
          "permits": 2792
        },
        "uncertain_edges": 0
      },
      "lesson": "即使可以确定没有 IAM 路径，缺少一致的读取结果也不能确认权限漂移。",
      "origin": "受控改写",
      "title": "缺少应用回执"
    }
  ]
};
