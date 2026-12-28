"""Check every five-day selection and every date against the Python interval planner."""

import json
import subprocess
import sys
from itertools import zip_longest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar import fixtures, oracle
from research.withdrawal_calendar.oracle import require

BROWSER = r"""
global.window=global;
require('./web/governance-calendar.js');
const mask=n=>n.toString(2).padStart(5,'0').split('').reverse().join('');
const row=values=>values.map(v=>v?3:0);
for(let t=1;t<32;t++) for(let g=1;g<32;g+=2) for(let b=0;b<32;b++){
  const v=WithdrawalCalendar.five(mask(t),mask(g),mask(b));
  console.log(JSON.stringify([t,g,b,v.shape,row(v.prior),row(v.changes),row(v.approx),
                              v.today,v.loss,v.guess]));
}
"""


def expected():
    engine = WithdrawalCalendar()
    for shape, person, masks in fixtures.grid():
        review = engine.prepare(person)
        baseline = review.baseline()
        trial = review.simulate(review.employee, [1])
        days = oracle.daily(person)
        oracle.check_baseline(person, days, engine.policy_atoms, baseline)
        prior = [len(need - held) for need, _, _, held in days]
        loss = oracle.check_trial(days, engine.policy_atoms, [1], trial)
        approx = oracle.last_end(days, [1])
        yield [*masks, shape, prior, loss, approx, loss[0], trial["lost_item_days"], sum(approx)]


def main():
    rows = subprocess.run(
        ["node", "-e", BROWSER], cwd=ROOT, text=True, stdout=subprocess.PIPE, check=True, timeout=60
    ).stdout.splitlines()
    for actual, reference in zip_longest(map(json.loads, rows), expected()):
        require(actual == reference, f"Calendar differs for {reference} vs {actual}")
    require(len(rows) == 15_872, "Incorrect five-day study size")
    print(
        f"{len(rows):,} schedules · {len(rows) * fixtures.DAYS:,} dates match Python and the daily check."
    )


if __name__ == "__main__":
    main()
