// 由 scripts/verify_pooled_postgres.py --write-web 生成。
window.POOLED_STUDY = {
  "actual_denied": 8,
  "actual_read": 16,
  "conditions": [
    {
      "actual_denied": 5,
      "actual_read": 8,
      "count": 13,
      "id": "clean",
      "ledger": {
        "denied": 5,
        "read": 8,
        "unknown": 0,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "locator": {
        "denied": 5,
        "read": 8,
        "unknown": 0,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "marker": {
        "denied": 5,
        "read": 8,
        "unknown": 0,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "title": "证据齐备"
    },
    {
      "actual_denied": 1,
      "actual_read": 1,
      "count": 2,
      "id": "no_receipt",
      "ledger": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "locator": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "marker": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "title": "移除应用回执"
    },
    {
      "actual_denied": 0,
      "actual_read": 1,
      "count": 1,
      "id": "no_marker",
      "ledger": {
        "denied": 0,
        "read": 0,
        "unknown": 1,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "locator": {
        "denied": 0,
        "read": 0,
        "unknown": 1,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "marker": {
        "denied": 0,
        "read": 0,
        "unknown": 1,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "title": "未写请求标记"
    },
    {
      "actual_denied": 0,
      "actual_read": 2,
      "count": 2,
      "id": "cross_marker",
      "ledger": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "locator": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "marker": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "title": "两个后端交换标记"
    },
    {
      "actual_denied": 0,
      "actual_read": 2,
      "count": 2,
      "id": "reuse",
      "ledger": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "locator": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "marker": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "title": "同一标记出现两次"
    },
    {
      "actual_denied": 0,
      "actual_read": 2,
      "count": 2,
      "id": "wrong_subject",
      "ledger": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "locator": {
        "denied": 0,
        "read": 2,
        "unknown": 0,
        "wrong_attribution": 2,
        "wrong_outcome": 0
      },
      "marker": {
        "denied": 0,
        "read": 2,
        "unknown": 0,
        "wrong_attribution": 2,
        "wrong_outcome": 0
      },
      "title": "请求和回执同时写错员工"
    },
    {
      "actual_denied": 2,
      "actual_read": 0,
      "count": 2,
      "id": "wrong_bundle",
      "ledger": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "locator": {
        "denied": 0,
        "read": 0,
        "unknown": 2,
        "wrong_attribution": 0,
        "wrong_outcome": 0
      },
      "marker": {
        "denied": 2,
        "read": 0,
        "unknown": 0,
        "wrong_attribution": 2,
        "wrong_outcome": 0
      },
      "title": "两个后端交换请求与回执"
    }
  ],
  "format": "accessrisk-pooled-postgres/v1",
  "formats": [
    "csv",
    "json"
  ],
  "ingested": 23,
  "marker_resets": 24,
  "markers_applied": 23,
  "native_statements": 24,
  "observations": 24,
  "overlap_rounds": 6,
  "pgaudit": "17.2",
  "postgres": "17.12",
  "replay_added": 0,
  "rounds": 6,
  "rows": [
    {
      "denied": 7,
      "id": "marker",
      "read": 10,
      "title": "请求标记与回执",
      "unknown": 7,
      "wrong_attribution": 4,
      "wrong_outcome": 0
    },
    {
      "denied": 5,
      "id": "locator",
      "read": 10,
      "title": "加独立审计位置",
      "unknown": 9,
      "wrong_attribution": 2,
      "wrong_outcome": 0
    },
    {
      "denied": 5,
      "id": "ledger",
      "read": 8,
      "title": "再核对派单账本",
      "unknown": 11,
      "wrong_attribution": 0,
      "wrong_outcome": 0
    }
  ],
  "sessions": 4,
  "subjects": 5
};
