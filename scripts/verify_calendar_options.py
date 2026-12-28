"""Compare each interactive candidate pool, policy and retained-source explanation."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.options.fixtures import examples
from research.withdrawal_calendar.run import selections

BROWSER = """
global.window = global;
for (const name of ['governance-batch-data', 'joint-data', 'joint-calendar-data', 'governance-calendar'])
  require('./web/' + name + '.js');
const rows = [];
for (const e of WITHDRAWAL_CALENDAR.data.examples) {
  const report = WithdrawalCalendar.validateRow(e, GOVERNANCE_BATCH.policy_atoms, JOINT_REVIEW.rules);
  for (const t of e.trials) {
    for (let flags = 0; flags < 4; flags++) {
      const choice = WithdrawalCalendar.optionsFor(report, t.remove, !!(flags & 1), !!(flags & 2));
      rows.push([e.id, t.remove, flags, choice]);
    }
  }
}
process.stdout.write(JSON.stringify(rows));
"""


def compact(choice):
    retained = []
    for entry in choice["retained"]:
        witness = entry["evidence"]
        retained.append(
            {
                **entry,
                "evidence": {key: witness[key] for key in ("kind", "start", "end", "items")},
            }
        )
    return {
        "recommended": choice["recommended"]["remove"],
        "feasible_count": choice["feasible_count"],
        "optimal_count": choice["optimal_count"],
        "retained": retained,
    }


def main():
    rows = json.loads(subprocess.check_output(["node", "-e", BROWSER], cwd=ROOT))
    actual = {(name, tuple(pool), flags): result for name, pool, flags, result in rows}
    calendar = WithdrawalCalendar()
    witnesses = alternatives = 0
    expected = set()
    for case in examples():
        review = calendar.prepare(case)
        ids = sorted({g["source"] for g in case["grants"]})
        for pool in selections(ids):
            for flags in range(4):
                key = case["id"], pool, flags
                expected.add(key)
                result = review.explain(
                    case["id"],
                    list(pool),
                    preserve_optional=bool(flags & 1),
                    conflicts_first=bool(flags & 2),
                )
                answer = compact(result)
                if actual.get(key) != answer:
                    raise ValueError((key, actual.get(key), answer))
                witnesses += len(answer["retained"])
                alternatives += sum(r["alternative"] is not None for r in answer["retained"])
    if set(actual) != expected or len(rows) != len(expected) or len(rows) != 160:
        raise ValueError("Missing or duplicate candidate pool and policy pair")
    print(
        f"Calendar options agree for {len(rows)} plans, {witnesses} retained sources "
        f"and {alternatives} feasible alternatives"
    )


if __name__ == "__main__":
    main()
