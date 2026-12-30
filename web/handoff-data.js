window.TERM_HANDOFF = {
  "T05": {
    "decision": "partial",
    "done": 1,
    "lost": "hold",
    "resumed": 1,
    "blind_attempts": 2,
    "renewed": 0,
    "initial": {
      "odoo": [
        "own",
        "none",
        "AB"
      ],
      "grafana": [
        "east",
        "south"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": [
        "B.self",
        "B.pool",
        "B.view"
      ]
    },
    "revisit": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east",
        "south"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": [
        "B.view"
      ]
    },
    "guarded": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": []
    },
    "blind": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": []
    },
    "final": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": []
    }
  },
  "T06": {
    "decision": "stale",
    "done": 0,
    "lost": null,
    "resumed": 0,
    "blind_attempts": 2,
    "renewed": 1,
    "initial": {
      "odoo": [
        "own",
        "none",
        "AB"
      ],
      "grafana": [
        "east",
        "south"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": [
        "B.self",
        "B.pool",
        "B.view"
      ]
    },
    "revisit": {
      "odoo": [
        "own",
        "none",
        "AB"
      ],
      "grafana": [
        "east",
        "south"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "revision": 2,
      "required": [
        "A.self",
        "A.pool",
        "A.view",
        "B.view"
      ],
      "missing": [],
      "excess": [
        "B.self",
        "B.pool"
      ]
    },
    "guarded": {
      "odoo": [
        "own",
        "none",
        "AB"
      ],
      "grafana": [
        "east",
        "south"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "revision": 2,
      "required": [
        "A.self",
        "A.pool",
        "A.view",
        "B.view"
      ],
      "missing": [],
      "excess": [
        "B.self",
        "B.pool"
      ]
    },
    "blind": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "revision": 2,
      "required": [
        "A.self",
        "A.pool",
        "A.view",
        "B.view"
      ],
      "missing": [
        "B.view"
      ],
      "excess": []
    },
    "final": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east",
        "south"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.view"
      ],
      "revision": 2,
      "required": [
        "A.self",
        "A.pool",
        "A.view",
        "B.view"
      ],
      "missing": [],
      "excess": []
    }
  },
  "T07": {
    "decision": "stale",
    "done": 0,
    "lost": null,
    "resumed": 0,
    "blind_attempts": 2,
    "renewed": 2,
    "initial": {
      "odoo": [
        "own",
        "none",
        "AB"
      ],
      "grafana": [
        "east",
        "south"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": [
        "B.self",
        "B.pool",
        "B.view"
      ]
    },
    "revisit": {
      "odoo": [
        "own",
        "none",
        "AB"
      ],
      "grafana": [
        "east",
        "direct"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": [
        "B.self",
        "B.pool",
        "B.view"
      ]
    },
    "guarded": {
      "odoo": [
        "own",
        "none",
        "AB"
      ],
      "grafana": [
        "east",
        "direct"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.self",
        "B.pool",
        "B.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": [
        "B.self",
        "B.pool",
        "B.view"
      ]
    },
    "blind": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east",
        "direct"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view",
        "B.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": [
        "B.view"
      ]
    },
    "final": {
      "odoo": [
        "own",
        "none",
        "A"
      ],
      "grafana": [
        "east"
      ],
      "rights": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "revision": 1,
      "required": [
        "A.self",
        "A.pool",
        "A.view"
      ],
      "missing": [],
      "excess": []
    }
  }
};
