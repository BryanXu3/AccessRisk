# What happens between renewals?

[Replay C01](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar) · [Edit five days](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~custom) · [Daily reference](oracle.py) · [Larger schedules](compact/README.md) · [Order sensitivity](compact/order/README.md)

C01 has two continuous routes to an east dashboard and one scheduled backup.
Removing either continuous grant alone preserves access. Removing both loses
three fields twice, for **12 permission-days**. The backup works today and
expires at the end of the task. It also has two interruptions.

| C01 after withdrawing sources 1 and 2 | Dec 13–15 | Dec 16–17 | Dec 18–20 | Dec 21–22 | Dec 23–24 |
| --- | --- | --- | --- | --- | --- |
| Dashboard required | Yes | Yes | Yes | Yes | Yes |
| Scheduled backup | Active | Absent | Active | Absent | Active |
| Newly missing fields per day | 0 | 3 | 0 | 3 | 0 |

The first gap is `[2026-12-16, 2026-12-18)`. The affected east fields are
`gross_minor`, `order_count` and `region` on `order_summary_board`.

## Reproduce

Run from the repository root. Only the unit tests need pytest. The web parity check also uses Node.js.

```sh
python3.12 -ISB research/withdrawal_calendar/run.py --check
python3.12 -ISB research/withdrawal_calendar/run.py --example C01 --remove 1 2
python3.12 -ISB research/withdrawal_calendar/run.py --example C03
python3.12 -ISB research/withdrawal_calendar/run.py --schedule 11111 11111 10101
python3.12 -ISB research/withdrawal_calendar/verify_web.py
.venv/bin/python -B -m pytest -q tests/test_withdrawal_calendar.py
```

`--schedule` accepts five days of required work, the source being removed and the backup, in that order. A `1` is an active day. In this example the backup is absent on days two and four. The [same selection in the browser](https://bryanxu3.github.io/AccessRisk/governance.html#joint/calendar~custom~11111.11111.10101) uses the published synthetic duty. `verify_web.py` needs Node.js to check every date against the browser implementation.

`--check` rebuilds the synthetic roster in a temporary directory and compares
[results.json](results.json) byte for byte. Use `--write` for a reviewed refresh.
An example defaults to its focus selection. An empty `--remove` keeps all grants.

## Four synthetic decisions

The [examples](fixtures.py) include every source subset. A shortcut that checks
only day zero records zero additional required fields for all four focus cases.

| ID | Requested change | Prior permission-days missing | New permission-days missing | Last-end estimate |
| --- | --- | ---: | ---: | ---: |
| C01 | Remove 1 and 2 with two interruptions in the backup | 0 | 12 | 0 |
| C02 | Same, with renewals starting exactly when each window expires | 0 | 0 | 0 |
| C03 | Remove 1 before a future north relief shift | 6 | 6 | 24 |
| C04 | Cancel 1, an east assignment scheduled only during a north shift | 12 | 0 | 12 |

C03 needs the dashboard on days `[6,10)`. Source 1 ends on day 8. Only
`[6,8)` becomes newly uncovered. In C04 the return east on day 8 has no
scheduled renewal, so the gap on `[8,12)` already exists.

## Scope and interface

Use [WithdrawalCalendar](../../src/accessrisk/withdrawal_calendar.py) with the
existing project environment.

```python
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.fixtures import examples

catalog = WithdrawalCalendar()
record = next(examples())
review = catalog.prepare(record)
before = review.baseline()
trial = review.simulate(record["id"], [1, 2])
print(catalog.dated(before["prior"]))
print(catalog.dated(trial["impact"]))
```

Post rows use `duty`, `region`, `start` and `end`. Grant rows use `source`, `role`,
`scope`, `via` (`direct` or `group`) and the same date format. Integer offsets
from 2026-12-13 include the start and exclude the end. Source IDs are local to
one employee. Removing a group source withdraws that person's membership.

One source can have many windows with identical role, scope and route type.
Overlaps count once. Selection withdraws all listed windows from day zero.
Use separate IDs for independently cancellable renewals. Unknown future
mappings, conflicting source definitions, departed employees and missing
tasks or grants stop the review.

The model splits at each boundary through the last task end. A prior gap was
already missing. A new gap loses a previously held requirement. Other lost
rights are optional or outside scope. During a break without approved tasks,
held rights count as outside scope. Adjacent intervals merge per action,
field and region. Each triple per day counts once. Windows index
`catalog.policy_atoms`. Conflicts count once per region and day.

Only explicit schedules count. The model neither predicts renewals nor uses
inactivity as authorization. It simulates a selection without ranking or
committing changes.

## Tests of the two shortcuts

The [design](PLAN.md) exhausts 31 nonempty task schedules, 16 day-zero selected
grant schedules and 32 possible backups over five days. Only one source is
withdrawn in this control. An unrelated, covered order task fixes the horizon.
The last-end shortcut fills every requirement and grant backward from its last
expiry to day zero. The original [joint study](../joint_withdrawal/) rejects
future starts and remains unchanged.

| Schedule shape | Schedules | Actual gaps | Day-zero misses | Last-end misses | Last-end false alarms | Last-end wrong dates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All continuous from day zero or empty | 150 | 55 | 30 | 0 | 0 | 0 |
| Single windows with a delayed start | 1,050 | 531 | 281 | 350 | 41 | 475 |
| At least one split schedule | 14,672 | 8,595 | 4,774 | 5,402 | 436 | 8,018 |
| All | 15,872 | 9,181 | 5,085 | 5,752 | 477 | 8,493 |

Misses and false alarms are wrong answers to whether any new loss occurs.
Checking only day zero cannot create a false alarm. Wrong dates count
schedules with any difference in affected days, including misses and false
alarms. `missed_case_item_days` sums true losses in wholly missed cases.
Most designs have split windows. These counts cannot estimate workplace
incidence.

The [daily check](oracle.py) expands duties independently using the owner policy,
a flat role matrix and frozen operation fields. It compares the exact daily
sets for prior, required, outside and optional changes, plus conflict counts.
Raw bit masks separately check the control outcomes before conversion to rows.

On the unchanged synthetic roster, all 4,501 eligible people and 16,908 subsets
(525,876 subset-days) agree with the original model on every shared result
field and with the daily check. The same 268 departed, 125 without active
grants and 106 with incomplete mappings remain excluded. This comparison checks
compatibility. The four examples and five-day controls test the new behavior.
