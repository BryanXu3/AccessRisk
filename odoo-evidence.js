window.ODOO_AUDIT = {
  "cases": [
    {
      "id": "C01",
      "role": "own",
      "companies": [
        "A"
      ],
      "required": [
        "A.self"
      ],
      "nominal": [
        "A.self"
      ],
      "primary": [
        "A.self",
        "A.pool"
      ],
      "primary_status": "ok",
      "observed": [
        "A.self",
        "A.pool"
      ],
      "search_status": "ok",
      "confirmed": [
        "A.self",
        "A.pool"
      ]
    },
    {
      "id": "C02",
      "role": "own",
      "companies": [
        "A"
      ],
      "required": [
        "A.self",
        "A.pool"
      ],
      "nominal": [
        "A.self"
      ],
      "primary": [
        "A.self",
        "A.pool"
      ],
      "primary_status": "ok",
      "observed": [
        "A.self",
        "A.pool"
      ],
      "search_status": "ok",
      "confirmed": [
        "A.self",
        "A.pool"
      ]
    },
    {
      "id": "C03",
      "role": "all",
      "companies": [
        "A"
      ],
      "required": [
        "A.self",
        "A.pool"
      ],
      "nominal": [
        "A.self",
        "A.pool",
        "A.peer"
      ],
      "primary": [
        "A.self",
        "A.pool",
        "A.peer"
      ],
      "primary_status": "ok",
      "observed": [
        "A.self",
        "A.pool",
        "A.peer"
      ],
      "search_status": "ok",
      "confirmed": [
        "A.self",
        "A.pool",
        "A.peer"
      ]
    },
    {
      "id": "C04",
      "role": "all",
      "companies": [
        "A",
        "B"
      ],
      "required": [
        "A.self",
        "A.pool"
      ],
      "nominal": [
        "A.self",
        "A.pool",
        "A.peer",
        "B.self",
        "B.pool",
        "B.peer"
      ],
      "primary": [
        "A.self",
        "A.pool",
        "A.peer"
      ],
      "primary_status": "ok",
      "observed": [
        "A.self",
        "A.pool",
        "A.peer",
        "B.self",
        "B.pool",
        "B.peer"
      ],
      "search_status": "ok",
      "confirmed": [
        "A.self",
        "A.pool",
        "A.peer",
        "B.self",
        "B.pool",
        "B.peer"
      ]
    },
    {
      "id": "C05",
      "role": "own",
      "companies": [
        "A",
        "B"
      ],
      "required": [
        "A.self",
        "A.pool"
      ],
      "nominal": [
        "A.self",
        "B.self"
      ],
      "primary": [
        "A.self",
        "A.pool"
      ],
      "primary_status": "ok",
      "observed": [
        "A.self",
        "A.pool",
        "B.self",
        "B.pool"
      ],
      "search_status": "ok",
      "confirmed": [
        "A.self",
        "A.pool",
        "B.self",
        "B.pool"
      ]
    },
    {
      "id": "C06",
      "role": "own",
      "companies": [
        "A",
        "B"
      ],
      "required": [
        "A.self",
        "A.pool",
        "B.self",
        "B.pool"
      ],
      "nominal": [
        "A.self",
        "B.self"
      ],
      "primary": [
        "A.self",
        "A.pool"
      ],
      "primary_status": "ok",
      "observed": [
        "A.self",
        "A.pool",
        "B.self",
        "B.pool"
      ],
      "search_status": "ok",
      "confirmed": [
        "A.self",
        "A.pool",
        "B.self",
        "B.pool"
      ]
    },
    {
      "id": "C07",
      "role": "none",
      "companies": [
        "A"
      ],
      "required": [
        "A.self",
        "A.pool"
      ],
      "nominal": [],
      "primary": [],
      "primary_status": "model_denied",
      "observed": [],
      "search_status": "model_denied",
      "confirmed": []
    },
    {
      "id": "C08",
      "role": "own",
      "companies": [
        "A"
      ],
      "required": [
        "A.self",
        "A.pool",
        "B.self",
        "B.pool"
      ],
      "nominal": [
        "A.self"
      ],
      "primary": [
        "A.self",
        "A.pool"
      ],
      "primary_status": "ok",
      "observed": [
        "A.self",
        "A.pool"
      ],
      "search_status": "ok",
      "confirmed": [
        "A.self",
        "A.pool"
      ]
    }
  ],
  "changes": [
    {
      "id": "C05",
      "required": [
        "A.self",
        "A.pool"
      ],
      "steps": [
        {
          "label": "保留两家公司",
          "role": "own",
          "companies": [
            "A",
            "B"
          ],
          "observed": [
            "A.self",
            "A.pool",
            "B.self",
            "B.pool"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool",
            "B.self",
            "B.pool"
          ]
        },
        {
          "label": "仅保留华东",
          "role": "own",
          "companies": [
            "A"
          ],
          "observed": [
            "A.self",
            "A.pool"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool"
          ]
        }
      ]
    },
    {
      "id": "C04",
      "required": [
        "A.self",
        "A.pool"
      ],
      "steps": [
        {
          "label": "全部单据 · 两家公司",
          "role": "all",
          "companies": [
            "A",
            "B"
          ],
          "observed": [
            "A.self",
            "A.pool",
            "A.peer",
            "B.self",
            "B.pool",
            "B.peer"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool",
            "A.peer",
            "B.self",
            "B.pool",
            "B.peer"
          ]
        },
        {
          "label": "改为个人单据",
          "role": "own",
          "companies": [
            "A",
            "B"
          ],
          "observed": [
            "A.self",
            "A.pool",
            "B.self",
            "B.pool"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool",
            "B.self",
            "B.pool"
          ]
        },
        {
          "label": "仅保留华东",
          "role": "own",
          "companies": [
            "A"
          ],
          "observed": [
            "A.self",
            "A.pool"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool"
          ]
        }
      ]
    },
    {
      "id": "C01",
      "required": [
        "A.self"
      ],
      "steps": [
        {
          "label": "个人单据",
          "role": "own",
          "companies": [
            "A"
          ],
          "observed": [
            "A.self",
            "A.pool"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool"
          ]
        },
        {
          "label": "取消销售组",
          "role": "none",
          "companies": [
            "A"
          ],
          "observed": [],
          "search_status": "model_denied",
          "confirmed": []
        }
      ]
    },
    {
      "id": "C09",
      "required": [
        "A.self",
        "A.pool"
      ],
      "steps": [
        {
          "label": "个人销售与开票",
          "role": "both",
          "companies": [
            "A"
          ],
          "observed": [
            "A.self",
            "A.pool"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool"
          ]
        },
        {
          "label": "只保留开票",
          "role": "invoice",
          "companies": [
            "A"
          ],
          "observed": [
            "A.self",
            "A.pool",
            "A.peer"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool",
            "A.peer"
          ]
        },
        {
          "label": "仅保留个人销售",
          "role": "own",
          "companies": [
            "A"
          ],
          "observed": [
            "A.self",
            "A.pool"
          ],
          "search_status": "ok",
          "confirmed": [
            "A.self",
            "A.pool"
          ]
        }
      ]
    }
  ],
  "sweep": {
    "total": 33,
    "reduced": 20,
    "expanded": 4,
    "unchanged": 9
  },
  "scores": {
    "nominal": {
      "cases": {
        "tp": 5,
        "fn": 1,
        "fp": 2,
        "tn": 0
      },
      "cells": {
        "tp": 10,
        "fn": 2,
        "fp": 5,
        "tn": 31
      },
      "missed": [
        "C01"
      ],
      "spurious": [
        "C02",
        "C06"
      ]
    },
    "primary": {
      "cases": {
        "tp": 5,
        "fn": 1,
        "fp": 1,
        "tn": 1
      },
      "cells": {
        "tp": 7,
        "fn": 5,
        "fp": 2,
        "tn": 34
      },
      "missed": [
        "C05"
      ],
      "spurious": [
        "C06"
      ]
    },
    "observed": {
      "cases": {
        "tp": 6,
        "fn": 0,
        "fp": 0,
        "tn": 2
      },
      "cells": {
        "tp": 12,
        "fn": 0,
        "fp": 0,
        "tn": 36
      },
      "missed": [],
      "spurious": []
    }
  },
  "cost": {
    "install_ms": 16455.66,
    "batches": 20,
    "calls": 8,
    "median_ms": 22.55,
    "p95_ms": 23.82,
    "verify_calls": 48,
    "verify_median_ms": 177.52,
    "verify_p95_ms": 184.7
  }
};
