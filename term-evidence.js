window.TERM_REVIEW = {
  "schema": "accessrisk.term.v1",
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
      "id": "T01",
      "title": "支援分两次到期",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S21",
      "board": "G21",
      "tickets": [
        {
          "id": "W11",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W12",
          "label": "华南接单",
          "start": "2026-12-25",
          "end": "2026-12-31",
          "rights": [
            "B.self",
            "B.pool"
          ],
          "optional": []
        },
        {
          "id": "W13",
          "label": "华南看板核数",
          "start": "2026-12-25",
          "end": "2027-01-02",
          "rights": [
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W11",
            "W12",
            "W13"
          ],
          "starting": [],
          "expired": [],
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
            "verified": true
          },
          "steps": [],
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "当前权限覆盖有效工单，未发现需要调整的授权来源。"
        },
        {
          "date": "2026-12-31",
          "active": [
            "W11",
            "W13"
          ],
          "starting": [],
          "expired": [
            "W12"
          ],
          "required": [
            "A.self",
            "A.pool",
            "A.view",
            "B.view"
          ],
          "allowed": [
            "A.self",
            "A.pool",
            "A.view",
            "B.view"
          ],
          "before": {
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
            "verified": true
          },
          "steps": [
            {
              "state": [
                "own",
                "none",
                "A",
                3
              ],
              "config": {
                "odoo": "个人销售 · 华东",
                "grafana": "华东查看团队、华南查看团队"
              },
              "rights": [
                "A.self",
                "A.pool",
                "A.view",
                "B.view"
              ],
              "conflicts": [],
              "verified": true,
              "system": "Odoo",
              "change": "公司范围改为华东"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": null,
          "reason": "华南接单已结束，核数仍需看板。收回华南报价，保留独立查看权限。"
        },
        {
          "date": "2027-01-02",
          "active": [
            "W11"
          ],
          "starting": [],
          "expired": [
            "W13"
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
              3
            ],
            "config": {
              "odoo": "个人销售 · 华东",
              "grafana": "华东查看团队、华南查看团队"
            },
            "rights": [
              "A.self",
              "A.pool",
              "A.view",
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
              "change": "退出华南查看团队"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": {
            "zone": "B",
            "expected": false,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 9.67,
                "listed": true,
                "get": 403
              },
              {
                "ms": 1012.91,
                "listed": true,
                "get": 403
              },
              {
                "ms": 5011.65,
                "listed": true,
                "get": 403
              },
              {
                "ms": 10014.99,
                "listed": true,
                "get": 403
              },
              {
                "ms": 20014.96,
                "listed": true,
                "get": 403
              },
              {
                "ms": 25015.39,
                "listed": true,
                "get": 403
              },
              {
                "ms": 28013.84,
                "listed": true,
                "get": 403
              },
              {
                "ms": 30014.8,
                "listed": false,
                "get": 403
              },
              {
                "ms": 32011.58,
                "listed": false,
                "get": 403
              }
            ]
          },
          "reason": "华南看板已无有效用途，移除相应来源。保留其他当班任务。"
        }
      ]
    },
    {
      "id": "T02",
      "title": "原单与续单同日交接",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S22",
      "board": "G22",
      "tickets": [
        {
          "id": "W21",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W22",
          "label": "华南支援",
          "start": "2026-12-25",
          "end": "2026-12-31",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        },
        {
          "id": "W23",
          "label": "华南支援",
          "start": "2026-12-31",
          "end": "2027-01-03",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W21",
            "W22"
          ],
          "starting": [],
          "expired": [],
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
            "verified": true
          },
          "steps": [],
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "当前权限覆盖有效工单，未发现需要调整的授权来源。"
        },
        {
          "date": "2026-12-31",
          "active": [
            "W21",
            "W23"
          ],
          "starting": [
            "W23"
          ],
          "expired": [
            "W22"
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
            "verified": true
          },
          "steps": [],
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "新单当日接续，仍有明确用途。保留现有访问，不先撤再开。"
        },
        {
          "date": "2027-01-03",
          "active": [
            "W21"
          ],
          "starting": [],
          "expired": [
            "W23"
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
            "verified": true
          },
          "steps": [
            {
              "state": [
                "own",
                "none",
                "A",
                3
              ],
              "config": {
                "odoo": "个人销售 · 华东",
                "grafana": "华东查看团队、华南查看团队"
              },
              "rights": [
                "A.self",
                "A.pool",
                "A.view",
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
              "change": "退出华南查看团队"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": {
            "zone": "B",
            "expected": false,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 10.27,
                "listed": true,
                "get": 403
              },
              {
                "ms": 1013.87,
                "listed": true,
                "get": 403
              },
              {
                "ms": 5011.19,
                "listed": true,
                "get": 403
              },
              {
                "ms": 10010.5,
                "listed": true,
                "get": 403
              },
              {
                "ms": 20017.43,
                "listed": true,
                "get": 403
              },
              {
                "ms": 25015.31,
                "listed": true,
                "get": 403
              },
              {
                "ms": 28014.49,
                "listed": true,
                "get": 403
              },
              {
                "ms": 30011.98,
                "listed": false,
                "get": 403
              },
              {
                "ms": 32013.81,
                "listed": false,
                "get": 403
              }
            ]
          },
          "reason": "华南报价和看板均无在期工单支持。移除华南公司范围和看板来源，保留华东当班权限。"
        }
      ]
    },
    {
      "id": "T03",
      "title": "两张单共用一块看板",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S23",
      "board": "G23",
      "tickets": [
        {
          "id": "W31",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W32",
          "label": "华南支援",
          "start": "2026-12-25",
          "end": "2026-12-31",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        },
        {
          "id": "W33",
          "label": "华南月末复盘",
          "start": "2026-12-29",
          "end": "2027-01-03",
          "rights": [
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W31",
            "W32",
            "W33"
          ],
          "starting": [],
          "expired": [],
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
              "change": "移除华南个人直授"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": null,
          "reason": "仍有其他授权路径覆盖任务。移除冗余来源，实际可见范围保持不变。"
        },
        {
          "date": "2026-12-31",
          "active": [
            "W31",
            "W33"
          ],
          "starting": [],
          "expired": [
            "W32"
          ],
          "required": [
            "A.self",
            "A.pool",
            "A.view",
            "B.view"
          ],
          "allowed": [
            "A.self",
            "A.pool",
            "A.view",
            "B.view"
          ],
          "before": {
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
            "verified": true
          },
          "steps": [
            {
              "state": [
                "own",
                "none",
                "A",
                3
              ],
              "config": {
                "odoo": "个人销售 · 华东",
                "grafana": "华东查看团队、华南查看团队"
              },
              "rights": [
                "A.self",
                "A.pool",
                "A.view",
                "B.view"
              ],
              "conflicts": [],
              "verified": true,
              "system": "Odoo",
              "change": "公司范围改为华东"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": null,
          "reason": "华南接单已结束，核数仍需看板。收回华南报价，保留独立查看权限。"
        },
        {
          "date": "2027-01-03",
          "active": [
            "W31"
          ],
          "starting": [],
          "expired": [
            "W33"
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
              3
            ],
            "config": {
              "odoo": "个人销售 · 华东",
              "grafana": "华东查看团队、华南查看团队"
            },
            "rights": [
              "A.self",
              "A.pool",
              "A.view",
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
              "change": "退出华南查看团队"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": {
            "zone": "B",
            "expected": false,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 8.48,
                "listed": true,
                "get": 403
              },
              {
                "ms": 1013.66,
                "listed": true,
                "get": 403
              },
              {
                "ms": 5013.91,
                "listed": true,
                "get": 403
              },
              {
                "ms": 10015.18,
                "listed": true,
                "get": 403
              },
              {
                "ms": 20017.36,
                "listed": true,
                "get": 403
              },
              {
                "ms": 25015.11,
                "listed": true,
                "get": 403
              },
              {
                "ms": 28011.91,
                "listed": true,
                "get": 403
              },
              {
                "ms": 30015.42,
                "listed": false,
                "get": 403
              },
              {
                "ms": 32013.39,
                "listed": false,
                "get": 403
              }
            ]
          },
          "reason": "华南看板已无有效用途，移除相应来源。保留其他当班任务。"
        }
      ]
    },
    {
      "id": "T04",
      "title": "下一张任务还没开始",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S24",
      "board": "G24",
      "tickets": [
        {
          "id": "W41",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W42",
          "label": "华南支援",
          "start": "2026-12-25",
          "end": "2026-12-31",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        },
        {
          "id": "W43",
          "label": "华南支援",
          "start": "2027-01-02",
          "end": "2027-01-08",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W41",
            "W42"
          ],
          "starting": [],
          "expired": [],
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
            "verified": true
          },
          "steps": [],
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "当前权限覆盖有效工单，未发现需要调整的授权来源。"
        },
        {
          "date": "2026-12-31",
          "active": [
            "W41"
          ],
          "starting": [],
          "expired": [
            "W42"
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
            "verified": true
          },
          "steps": [
            {
              "state": [
                "own",
                "none",
                "A",
                3
              ],
              "config": {
                "odoo": "个人销售 · 华东",
                "grafana": "华东查看团队、华南查看团队"
              },
              "rights": [
                "A.self",
                "A.pool",
                "A.view",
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
              "change": "退出华南查看团队"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": {
            "zone": "B",
            "expected": false,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 7.91,
                "listed": true,
                "get": 403
              },
              {
                "ms": 1013.81,
                "listed": true,
                "get": 403
              },
              {
                "ms": 5014.24,
                "listed": true,
                "get": 403
              },
              {
                "ms": 10013.75,
                "listed": true,
                "get": 403
              },
              {
                "ms": 20014.16,
                "listed": true,
                "get": 403
              },
              {
                "ms": 25015.0,
                "listed": true,
                "get": 403
              },
              {
                "ms": 28013.13,
                "listed": true,
                "get": 403
              },
              {
                "ms": 30014.36,
                "listed": false,
                "get": 403
              },
              {
                "ms": 32014.22,
                "listed": false,
                "get": 403
              }
            ]
          },
          "reason": "华南报价和看板均无在期工单支持。移除华南公司范围和看板来源，保留华东当班权限。"
        },
        {
          "date": "2027-01-02",
          "active": [
            "W41",
            "W43"
          ],
          "starting": [
            "W43"
          ],
          "expired": [],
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
              "change": "加入华南查看团队"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": {
            "zone": "B",
            "expected": true,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 11.3,
                "listed": false,
                "get": 404
              },
              {
                "ms": 1017.15,
                "listed": false,
                "get": 404
              },
              {
                "ms": 5014.55,
                "listed": false,
                "get": 404
              },
              {
                "ms": 10015.22,
                "listed": false,
                "get": 404
              },
              {
                "ms": 20015.1,
                "listed": false,
                "get": 404
              },
              {
                "ms": 25021.53,
                "listed": false,
                "get": 404
              },
              {
                "ms": 28017.39,
                "listed": false,
                "get": 404
              },
              {
                "ms": 30016.08,
                "listed": false,
                "get": 200
              },
              {
                "ms": 32019.57,
                "listed": true,
                "get": 200
              },
              {
                "ms": 35015.46,
                "listed": true,
                "get": 200
              }
            ]
          },
          "reason": "本期有效任务尚有缺口。只补齐获批范围，按员工身份核验。"
        }
      ]
    },
    {
      "id": "T05",
      "title": "报价已收，看板待收",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S25",
      "board": "G25",
      "tickets": [
        {
          "id": "W51",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W52",
          "label": "华南支援",
          "start": "2026-12-25",
          "end": "2026-12-30",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W51"
          ],
          "starting": [],
          "expired": [
            "W52"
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
              3
            ],
            "config": {
              "odoo": "个人销售 · 华东",
              "grafana": "华东查看团队、华南查看团队"
            },
            "rights": [
              "A.self",
              "A.pool",
              "A.view",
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
              "change": "退出华南查看团队"
            }
          ],
          "status": "plan",
          "guard": {
            "status": "partial",
            "reason": "已核对前 1 步，保留已确认的结果。只复核剩余步骤。",
            "old_steps": [
              "公司范围改为华东",
              "退出华南查看团队"
            ]
          },
          "probe": {
            "zone": "B",
            "expected": false,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 9.06,
                "listed": true,
                "get": 403
              },
              {
                "ms": 1024.67,
                "listed": true,
                "get": 403
              },
              {
                "ms": 5023.57,
                "listed": true,
                "get": 403
              },
              {
                "ms": 10023.7,
                "listed": true,
                "get": 403
              },
              {
                "ms": 20020.49,
                "listed": true,
                "get": 403
              },
              {
                "ms": 25022.9,
                "listed": true,
                "get": 403
              },
              {
                "ms": 28025.26,
                "listed": true,
                "get": 403
              },
              {
                "ms": 30015.21,
                "listed": false,
                "get": 403
              },
              {
                "ms": 32023.39,
                "listed": false,
                "get": 403
              }
            ]
          },
          "reason": "华南看板已无有效用途，移除相应来源。保留其他当班任务。"
        }
      ]
    },
    {
      "id": "T06",
      "title": "审批后补了一张续单",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S26",
      "board": "G26",
      "tickets": [
        {
          "id": "W61",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W62",
          "label": "华南支援",
          "start": "2026-12-25",
          "end": "2026-12-30",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        },
        {
          "id": "W63",
          "label": "华南看板核数",
          "start": "2026-12-30",
          "end": "2027-01-08",
          "rights": [
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W61",
            "W63"
          ],
          "starting": [
            "W63"
          ],
          "expired": [
            "W62"
          ],
          "required": [
            "A.self",
            "A.pool",
            "A.view",
            "B.view"
          ],
          "allowed": [
            "A.self",
            "A.pool",
            "A.view",
            "B.view"
          ],
          "before": {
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
            "verified": true
          },
          "steps": [
            {
              "state": [
                "own",
                "none",
                "A",
                3
              ],
              "config": {
                "odoo": "个人销售 · 华东",
                "grafana": "华东查看团队、华南查看团队"
              },
              "rights": [
                "A.self",
                "A.pool",
                "A.view",
                "B.view"
              ],
              "conflicts": [],
              "verified": true,
              "system": "Odoo",
              "change": "公司范围改为华东"
            }
          ],
          "status": "plan",
          "guard": {
            "status": "stale",
            "reason": "岗位、工单或清单版本已变化。废止旧步骤，按最新任务重新送审。",
            "old_steps": [
              "公司范围改为华东",
              "退出华南查看团队"
            ]
          },
          "probe": null,
          "reason": "华南接单已结束，核数仍需看板。收回华南报价，保留独立查看权限。"
        }
      ]
    },
    {
      "id": "T07",
      "title": "团队授权改成了直授",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S27",
      "board": "G27",
      "tickets": [
        {
          "id": "W71",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W72",
          "label": "华南支援",
          "start": "2026-12-25",
          "end": "2026-12-30",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W71"
          ],
          "starting": [],
          "expired": [
            "W72"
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
              17
            ],
            "config": {
              "odoo": "个人销售 · 华东和华南",
              "grafana": "华东查看团队、华南个人直授"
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
                "A",
                17
              ],
              "config": {
                "odoo": "个人销售 · 华东",
                "grafana": "华东查看团队、华南个人直授"
              },
              "rights": [
                "A.self",
                "A.pool",
                "A.view",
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
              "change": "移除华南个人直授"
            }
          ],
          "status": "plan",
          "guard": {
            "status": "stale",
            "reason": "能做的事相同，授权来源却已改变。按新的来源重新送审。",
            "old_steps": [
              "公司范围改为华东",
              "退出华南查看团队"
            ]
          },
          "probe": {
            "zone": "B",
            "expected": false,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 8.02,
                "listed": true,
                "get": 403
              },
              {
                "ms": 1025.98,
                "listed": true,
                "get": 403
              },
              {
                "ms": 5012.96,
                "listed": true,
                "get": 403
              },
              {
                "ms": 10027.66,
                "listed": true,
                "get": 403
              },
              {
                "ms": 20027.09,
                "listed": true,
                "get": 403
              },
              {
                "ms": 25028.45,
                "listed": true,
                "get": 403
              },
              {
                "ms": 28029.31,
                "listed": true,
                "get": 403
              },
              {
                "ms": 30027.47,
                "listed": false,
                "get": 403
              },
              {
                "ms": 32028.46,
                "listed": false,
                "get": 403
              }
            ]
          },
          "reason": "华南报价和看板均无在期工单支持。移除华南公司范围和看板来源，保留华东当班权限。"
        }
      ]
    },
    {
      "id": "T08",
      "title": "职责短暂重叠",
      "department": "销售内控部",
      "job": "报价复核员",
      "erp": "S28",
      "board": "G28",
      "tickets": [
        {
          "id": "W81",
          "label": "复核华东报价",
          "start": "2026-12-23",
          "end": "2027-01-19",
          "rights": [
            "A.self",
            "A.pool",
            "A.peer",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W82",
          "label": "维护华东看板",
          "start": "2026-12-31",
          "end": "2027-01-02",
          "rights": [
            "A.view",
            "A.edit"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W81"
          ],
          "starting": [],
          "expired": [],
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
            "verified": true
          },
          "steps": [],
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "当前权限覆盖有效工单，未发现需要调整的授权来源。"
        },
        {
          "date": "2026-12-31",
          "active": [
            "W81",
            "W82"
          ],
          "starting": [
            "W82"
          ],
          "expired": [],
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
            "verified": true
          },
          "steps": [],
          "status": "blocked",
          "guard": null,
          "probe": null,
          "reason": "在期任务触发同区职责冲突。请拆分复核与看板编辑。"
        },
        {
          "date": "2027-01-02",
          "active": [
            "W81"
          ],
          "starting": [],
          "expired": [
            "W82"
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
            "verified": true
          },
          "steps": [],
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "已到期的额外权限不在当前配置中。现有访问满足仍有效的任务，无须再撤。"
        }
      ]
    },
    {
      "id": "T09",
      "title": "最后一张工单到期",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S29",
      "board": "G29",
      "tickets": [
        {
          "id": "W91",
          "label": "华东当班",
          "start": "2026-12-23",
          "end": "2027-01-01",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W91"
          ],
          "starting": [],
          "expired": [],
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
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "当前权限覆盖有效工单，未发现需要调整的授权来源。"
        },
        {
          "date": "2027-01-01",
          "active": [],
          "starting": [],
          "expired": [
            "W91"
          ],
          "required": [],
          "allowed": [],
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
          "status": "hold",
          "guard": null,
          "probe": null,
          "reason": "没有在期工单。先确认是否存在未登记职责，不据此推断离岗。"
        }
      ]
    },
    {
      "id": "T10",
      "title": "工单清单缺页",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S30",
      "board": "G30",
      "tickets": [
        {
          "id": "W101",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W102",
          "label": "华南支援",
          "start": "2026-12-25",
          "end": "2026-12-30",
          "rights": [
            "B.self",
            "B.pool",
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W101"
          ],
          "starting": [],
          "expired": [
            "W102"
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
          "before": null,
          "steps": [],
          "status": "hold",
          "guard": null,
          "probe": null,
          "reason": "工单清单不完整或快照未在当天确认。补齐证据后再审核，暂不变更。"
        }
      ]
    },
    {
      "id": "T11",
      "title": "从维护转为复核",
      "department": "销售内控部",
      "job": "报价复核员",
      "erp": "S31",
      "board": "G31",
      "tickets": [
        {
          "id": "W111",
          "label": "维护华东看板",
          "start": "2026-12-24",
          "end": "2026-12-31",
          "rights": [
            "A.view",
            "A.edit"
          ],
          "optional": []
        },
        {
          "id": "W112",
          "label": "复核华东报价",
          "start": "2026-12-31",
          "end": "2027-01-08",
          "rights": [
            "A.self",
            "A.pool",
            "A.peer",
            "A.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W111"
          ],
          "starting": [],
          "expired": [],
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
            "verified": true
          },
          "steps": [],
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "当前权限覆盖有效工单，未发现需要调整的授权来源。"
        },
        {
          "date": "2026-12-31",
          "active": [
            "W112"
          ],
          "starting": [
            "W112"
          ],
          "expired": [
            "W111"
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
            "verified": true
          },
          "steps": [
            {
              "state": [
                "none",
                "none",
                "A",
                5
              ],
              "config": {
                "odoo": "无销售组 · 华东",
                "grafana": "华东查看团队、华东编辑团队"
              },
              "rights": [
                "A.view",
                "A.edit"
              ],
              "conflicts": [],
              "verified": true,
              "system": "Grafana",
              "change": "加入华东查看团队"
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
              "system": "Grafana",
              "change": "退出华东编辑团队"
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
          "status": "plan",
          "guard": null,
          "probe": null,
          "reason": "先保留查看，再移除编辑，最后开放复核，避免职责重叠。"
        }
      ]
    },
    {
      "id": "T12",
      "title": "现有角色粒度不足",
      "department": "渠道销售部",
      "job": "客户代表",
      "erp": "S32",
      "board": "G32",
      "tickets": [
        {
          "id": "W121",
          "label": "只跟进本人",
          "start": "2026-12-23",
          "end": "2027-01-03",
          "rights": [
            "A.self"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W121"
          ],
          "starting": [],
          "expired": [],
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
          "status": "blocked",
          "guard": null,
          "probe": null,
          "reason": "个人销售还可读取待分配报价。没有只允许本人报价的合规角色。"
        },
        {
          "date": "2027-01-03",
          "active": [],
          "starting": [],
          "expired": [
            "W121"
          ],
          "required": [],
          "allowed": [],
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
          "status": "hold",
          "guard": null,
          "probe": null,
          "reason": "没有在期工单。先确认是否存在未登记职责，不据此推断离岗。"
        }
      ]
    },
    {
      "id": "T13",
      "title": "明天开始华南核数",
      "department": "销售运营部",
      "job": "跨区接单员",
      "erp": "S33",
      "board": "G33",
      "tickets": [
        {
          "id": "W131",
          "label": "华东当班",
          "start": "2026-12-16",
          "end": "2027-01-29",
          "rights": [
            "A.self",
            "A.pool",
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W132",
          "label": "华南看板核数",
          "start": "2026-12-31",
          "end": "2027-01-06",
          "rights": [
            "B.view"
          ],
          "optional": []
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W131"
          ],
          "starting": [],
          "expired": [],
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
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "当前权限覆盖有效工单，未发现需要调整的授权来源。"
        },
        {
          "date": "2026-12-31",
          "active": [
            "W131",
            "W132"
          ],
          "starting": [
            "W132"
          ],
          "expired": [],
          "required": [
            "A.self",
            "A.pool",
            "A.view",
            "B.view"
          ],
          "allowed": [
            "A.self",
            "A.pool",
            "A.view",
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
                "A",
                3
              ],
              "config": {
                "odoo": "个人销售 · 华东",
                "grafana": "华东查看团队、华南查看团队"
              },
              "rights": [
                "A.self",
                "A.pool",
                "A.view",
                "B.view"
              ],
              "conflicts": [],
              "verified": true,
              "system": "Grafana",
              "change": "加入华南查看团队"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": {
            "zone": "B",
            "expected": true,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 8.31,
                "listed": false,
                "get": 404
              },
              {
                "ms": 1020.73,
                "listed": false,
                "get": 404
              },
              {
                "ms": 5028.62,
                "listed": false,
                "get": 404
              },
              {
                "ms": 10027.64,
                "listed": false,
                "get": 404
              },
              {
                "ms": 20028.03,
                "listed": false,
                "get": 404
              },
              {
                "ms": 25030.33,
                "listed": false,
                "get": 404
              },
              {
                "ms": 28026.38,
                "listed": false,
                "get": 404
              },
              {
                "ms": 30031.8,
                "listed": true,
                "get": 200
              },
              {
                "ms": 32024.56,
                "listed": true,
                "get": 200
              }
            ]
          },
          "reason": "本期有效任务尚有缺口。只补齐获批范围，按员工身份核验。"
        }
      ]
    },
    {
      "id": "T14",
      "title": "审批明确允许待分配",
      "department": "渠道销售部",
      "job": "小组接单员",
      "erp": "S34",
      "board": "G34",
      "tickets": [
        {
          "id": "W142",
          "label": "华东看板核数",
          "start": "2026-12-22",
          "end": "2027-01-01",
          "rights": [
            "A.view"
          ],
          "optional": []
        },
        {
          "id": "W141",
          "label": "跟进本组报价",
          "start": "2026-12-22",
          "end": "2027-01-17",
          "rights": [
            "A.self"
          ],
          "optional": [
            "A.pool"
          ]
        }
      ],
      "points": [
        {
          "date": "2026-12-30",
          "active": [
            "W142",
            "W141"
          ],
          "starting": [],
          "expired": [],
          "required": [
            "A.self",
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
          "status": "match",
          "guard": null,
          "probe": null,
          "reason": "现有角色还包含审批明确允许的附带权限，在当前目录中无法再缩小。"
        },
        {
          "date": "2027-01-01",
          "active": [
            "W141"
          ],
          "starting": [],
          "expired": [
            "W142"
          ],
          "required": [
            "A.self"
          ],
          "allowed": [
            "A.self",
            "A.pool"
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
              "change": "退出华东查看团队"
            }
          ],
          "status": "plan",
          "guard": null,
          "probe": {
            "zone": "A",
            "expected": false,
            "outcome": "confirmed",
            "samples": [
              {
                "ms": 6.87,
                "listed": true,
                "get": 403
              },
              {
                "ms": 1009.64,
                "listed": true,
                "get": 403
              },
              {
                "ms": 5012.88,
                "listed": true,
                "get": 403
              },
              {
                "ms": 10012.85,
                "listed": true,
                "get": 403
              },
              {
                "ms": 20009.69,
                "listed": true,
                "get": 403
              },
              {
                "ms": 25014.48,
                "listed": true,
                "get": 403
              },
              {
                "ms": 28011.48,
                "listed": true,
                "get": 403
              },
              {
                "ms": 30008.77,
                "listed": false,
                "get": 403
              },
              {
                "ms": 32014.14,
                "listed": false,
                "get": 403
              }
            ]
          },
          "reason": "按仍在生效的任务调整授权。每一步都要复核保留项及已移除的路径。"
        }
      ]
    }
  ]
};
