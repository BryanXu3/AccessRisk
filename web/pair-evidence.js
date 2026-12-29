window.PAIR_AUDIT = {
  "as_of": "2026-12-29",
  "catalog": {
    "A.self": "华东 · 本人报价",
    "A.pool": "华东 · 待分配报价",
    "A.peer": "华东 · 同事报价",
    "A.view": "华东 · 查看看板",
    "A.edit": "华东 · 编辑看板",
    "B.self": "华南 · 本人报价",
    "B.pool": "华南 · 待分配报价",
    "B.peer": "华南 · 同事报价",
    "B.view": "华南 · 查看看板",
    "B.edit": "华南 · 编辑看板"
  },
  "cases": [
    {
      "id": "E01",
      "title": "跨区调岗",
      "department": "销售运营部",
      "job": "华东接单员",
      "erp": "S01",
      "board": "G01",
      "status": "plan",
      "tasks": [
        "接手华东报价",
        "查看华东销售看板"
      ],
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "allowed": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "before": {
        "state": [
          "own",
          "none",
          "AB",
          18
        ],
        "config": {
          "odoo": "个人销售 · 华东和华南",
          "grafana": "华南查看团队、华南个人直授"
        },
        "rights": [
          "A.self",
          "A.pool",
          "B.self",
          "B.pool",
          "B.view"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [
        {
          "state": [
            "own",
            "none",
            "A",
            18
          ],
          "config": {
            "odoo": "个人销售 · 华东",
            "grafana": "华南查看团队、华南个人直授"
          },
          "rights": [
            "A.self",
            "A.pool",
            "B.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Odoo",
          "change": "公司范围改为华东"
        },
        {
          "state": [
            "own",
            "none",
            "A",
            2
          ],
          "config": {
            "odoo": "个人销售 · 华东",
            "grafana": "华南查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "B.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "移除华南个人直授",
          "immediate": {
            "listed": [
              "B.view"
            ],
            "get": {
              "A": 403,
              "B": 200
            }
          }
        },
        {
          "state": [
            "own",
            "none",
            "A",
            0
          ],
          "config": {
            "odoo": "个人销售 · 华东",
            "grafana": "无看板授权"
          },
          "rights": [
            "A.self",
            "A.pool"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "退出华南查看团队",
          "immediate": {
            "listed": [
              "B.view"
            ],
            "get": {
              "A": 403,
              "B": 403
            }
          }
        },
        {
          "state": [
            "own",
            "none",
            "A",
            1
          ],
          "config": {
            "odoo": "个人销售 · 华东",
            "grafana": "华东查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "加入华东查看团队",
          "immediate": {
            "listed": [
              "A.view"
            ],
            "get": {
              "A": 200,
              "B": 403
            }
          }
        }
      ],
      "reason": "华南查看来自团队和个人直授。两条路径都撤完，旧看板才会消失。"
    },
    {
      "id": "E02",
      "title": "接手报价复核",
      "department": "销售内控部",
      "job": "报价复核员",
      "erp": "S02",
      "board": "G02",
      "status": "plan",
      "tasks": [
        "复核华东全组报价",
        "查看华东销售看板"
      ],
      "required": [
        "A.self",
        "A.pool",
        "A.peer",
        "A.view"
      ],
      "allowed": [
        "A.self",
        "A.pool",
        "A.peer",
        "A.view"
      ],
      "before": {
        "state": [
          "own",
          "none",
          "A",
          4
        ],
        "config": {
          "odoo": "个人销售 · 华东",
          "grafana": "华东编辑团队"
        },
        "rights": [
          "A.self",
          "A.pool",
          "A.view",
          "A.edit"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [
        {
          "state": [
            "own",
            "none",
            "A",
            5
          ],
          "config": {
            "odoo": "个人销售 · 华东",
            "grafana": "华东查看团队、华东编辑团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.view",
            "A.edit"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "加入华东查看团队",
          "immediate": {
            "listed": [
              "A.view"
            ],
            "get": {
              "A": 200,
              "B": 403
            }
          }
        },
        {
          "state": [
            "own",
            "none",
            "A",
            1
          ],
          "config": {
            "odoo": "个人销售 · 华东",
            "grafana": "华东查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "退出华东编辑团队",
          "immediate": {
            "listed": [
              "A.view"
            ],
            "get": {
              "A": 200,
              "B": 403
            }
          }
        },
        {
          "state": [
            "all",
            "none",
            "A",
            1
          ],
          "config": {
            "odoo": "全部报价 · 华东",
            "grafana": "华东查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.peer",
            "A.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Odoo",
          "change": "销售组改为全部报价"
        }
      ],
      "reason": "保留查看并撤下编辑后，再核对同事报价。先扩大报价范围会让两项职责重叠。",
      "comparison": {
        "conflict_steps": 2,
        "total_steps": 3
      }
    },
    {
      "id": "E03",
      "title": "同区职责重叠",
      "department": "经营分析部",
      "job": "看板维护员",
      "erp": "S03",
      "board": "G03",
      "status": "plan",
      "tasks": [
        "维护华东销售看板"
      ],
      "required": [
        "A.view",
        "A.edit"
      ],
      "allowed": [
        "A.view",
        "A.edit"
      ],
      "before": {
        "state": [
          "all",
          "none",
          "A",
          4
        ],
        "config": {
          "odoo": "全部报价 · 华东",
          "grafana": "华东编辑团队"
        },
        "rights": [
          "A.self",
          "A.pool",
          "A.peer",
          "A.view",
          "A.edit"
        ],
        "conflicts": [
          "华东同事报价与看板编辑须由不同人承担"
        ],
        "verified": true
      },
      "steps": [
        {
          "state": [
            "none",
            "none",
            "A",
            4
          ],
          "config": {
            "odoo": "无销售组 · 华东",
            "grafana": "华东编辑团队"
          },
          "rights": [
            "A.view",
            "A.edit"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Odoo",
          "change": "销售组改为无销售组"
        }
      ],
      "reason": "逐步保留已满足的任务，优先减少非必需权限，再减少授权来源与变更次数。"
    },
    {
      "id": "E04",
      "title": "临时支援华南",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S04",
      "board": "G04",
      "status": "plan",
      "tasks": [
        "接手华东报价",
        "查看华东销售看板",
        "接手华南报价",
        "查看华南销售看板"
      ],
      "required": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "allowed": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "before": {
        "state": [
          "own",
          "none",
          "A",
          1
        ],
        "config": {
          "odoo": "个人销售 · 华东",
          "grafana": "华东查看团队"
        },
        "rights": [
          "A.self",
          "A.pool",
          "A.view"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [
        {
          "state": [
            "own",
            "none",
            "AB",
            1
          ],
          "config": {
            "odoo": "个人销售 · 华东和华南",
            "grafana": "华东查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.view",
            "B.self",
            "B.pool"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Odoo",
          "change": "公司范围改为华东和华南"
        },
        {
          "state": [
            "own",
            "none",
            "AB",
            3
          ],
          "config": {
            "odoo": "个人销售 · 华东和华南",
            "grafana": "华东查看团队、华南查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.view",
            "B.self",
            "B.pool",
            "B.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "加入华南查看团队",
          "immediate": {
            "listed": [
              "A.view"
            ],
            "get": {
              "A": 200,
              "B": 404
            }
          }
        }
      ],
      "reason": "逐步保留已满足的任务，优先减少非必需权限，再减少授权来源与变更次数。"
    },
    {
      "id": "E05",
      "title": "只可看本人",
      "department": "销售运营部",
      "job": "个人跟单员",
      "erp": "S05",
      "board": "G05",
      "status": "blocked",
      "tasks": [
        "仅跟进本人报价"
      ],
      "required": [
        "A.self"
      ],
      "allowed": [
        "A.self"
      ],
      "before": {
        "state": [
          "own",
          "none",
          "A",
          0
        ],
        "config": {
          "odoo": "个人销售 · 华东",
          "grafana": "无看板授权"
        },
        "rights": [
          "A.self",
          "A.pool"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [],
      "reason": "个人销售仍能读待分配报价。现有角色无法只保留本人报价，需要更细的记录规则。"
    },
    {
      "id": "E06",
      "title": "任务相互冲突",
      "department": "经营分析部",
      "job": "复核兼维护",
      "erp": "S06",
      "board": "G06",
      "status": "blocked",
      "tasks": [
        "复核华东全组报价",
        "维护华东销售看板"
      ],
      "required": [
        "A.self",
        "A.pool",
        "A.peer",
        "A.view",
        "A.edit"
      ],
      "allowed": [
        "A.self",
        "A.pool",
        "A.peer",
        "A.view",
        "A.edit"
      ],
      "before": {
        "state": [
          "own",
          "none",
          "A",
          1
        ],
        "config": {
          "odoo": "个人销售 · 华东",
          "grafana": "华东查看团队"
        },
        "rights": [
          "A.self",
          "A.pool",
          "A.view"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [],
      "reason": "任务本身要求同时查看同区同事报价和编辑看板。请将两项职责分派给不同员工。"
    },
    {
      "id": "E07",
      "title": "账号映射缺失",
      "department": "销售运营部",
      "job": "华东接单员",
      "erp": "S07",
      "board": null,
      "status": "hold",
      "tasks": [],
      "required": [],
      "allowed": [],
      "before": null,
      "steps": [],
      "reason": "身份缺失或重复，请先核对员工与两个系统的唯一账号映射。"
    },
    {
      "id": "E08",
      "title": "当班权限吻合",
      "department": "销售运营部",
      "job": "华东接单员",
      "erp": "S08",
      "board": "G08",
      "status": "match",
      "tasks": [
        "接手华东报价",
        "查看华东销售看板"
      ],
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "allowed": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "before": {
        "state": [
          "own",
          "none",
          "A",
          1
        ],
        "config": {
          "odoo": "个人销售 · 华东",
          "grafana": "华东查看团队"
        },
        "rights": [
          "A.self",
          "A.pool",
          "A.view"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [],
      "reason": "已满足任务，在当前可调整的授权中没有更小的可达方案。"
    },
    {
      "id": "E09",
      "title": "双岗职责交回",
      "department": "财务共享部",
      "job": "双岗交接",
      "erp": "S09",
      "board": "G09",
      "status": "plan",
      "tasks": [
        "职责交回"
      ],
      "required": [],
      "allowed": [],
      "before": {
        "state": [
          "own",
          "invoice",
          "A",
          1
        ],
        "config": {
          "odoo": "个人销售、开票 · 华东",
          "grafana": "华东查看团队"
        },
        "rights": [
          "A.self",
          "A.pool",
          "A.view"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [
        {
          "state": [
            "own",
            "none",
            "A",
            1
          ],
          "config": {
            "odoo": "个人销售 · 华东",
            "grafana": "华东查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Odoo",
          "change": "移除开票组"
        },
        {
          "state": [
            "none",
            "none",
            "A",
            1
          ],
          "config": {
            "odoo": "无销售组 · 华东",
            "grafana": "华东查看团队"
          },
          "rights": [
            "A.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Odoo",
          "change": "销售组改为无销售组"
        },
        {
          "state": [
            "none",
            "none",
            "A",
            0
          ],
          "config": {
            "odoo": "无销售组 · 华东",
            "grafana": "无看板授权"
          },
          "rights": [],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "退出华东查看团队",
          "immediate": {
            "listed": [
              "A.view"
            ],
            "get": {
              "A": 403,
              "B": 403
            }
          }
        }
      ],
      "reason": "先撤财务组。先撤个人销售会短暂放开同事报价。"
    },
    {
      "id": "E10",
      "title": "重复授权清理",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S10",
      "board": "G10",
      "status": "plan",
      "tasks": [
        "接手华东报价",
        "查看华东销售看板",
        "接手华南报价",
        "查看华南销售看板"
      ],
      "required": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "allowed": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "before": {
        "state": [
          "own",
          "none",
          "AB",
          19
        ],
        "config": {
          "odoo": "个人销售 · 华东和华南",
          "grafana": "华东查看团队、华南查看团队、华南个人直授"
        },
        "rights": [
          "A.self",
          "A.pool",
          "A.view",
          "B.self",
          "B.pool",
          "B.view"
        ],
        "conflicts": [],
        "verified": true
      },
      "steps": [
        {
          "state": [
            "own",
            "none",
            "AB",
            3
          ],
          "config": {
            "odoo": "个人销售 · 华东和华南",
            "grafana": "华东查看团队、华南查看团队"
          },
          "rights": [
            "A.self",
            "A.pool",
            "A.view",
            "B.self",
            "B.pool",
            "B.view"
          ],
          "conflicts": [],
          "verified": true,
          "system": "Grafana",
          "change": "移除华南个人直授",
          "immediate": {
            "listed": [
              "A.view",
              "B.view"
            ],
            "get": {
              "A": 200,
              "B": 200
            }
          }
        }
      ],
      "reason": "有效访问不变。清理重复的授权路径，避免以后只撤一条仍能访问。"
    }
  ],
  "stats": {
    "odoo_states": 18,
    "grafana_states": 32,
    "checked": 23,
    "elapsed_ms": 3541.62
  }
};
