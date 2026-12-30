# A directory change can outlast the grant that allowed it

[Limit in the same transaction](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/safe/1) · [Delay the limit](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/1) · [Inspect the final value](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/4)

[Protocol](PROTOCOL.md) · [Per-person paths](results.json) · [Forward observations](forward.json) · [Reverse observations](reverse.json)

All twelve synthetic employees reached the strict quotation and dashboard target.
The same Odoo accounts kept read and edit access in **all 21 original employee-region
pairs** at every measured step. Their 36 checkpoints matched the earlier
[quotation and dashboard paths](../README.md). Both directory endpoints matched
the [bounded contact experiment](../contacts/README.md) for all twelve people.
The additional directory decisions and the original approvals are simulated.

[![HB6XF can edit the South directory before the delayed limit takes effect](../../../docs/images/combined.png)](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/1)

## One extra commit

HB6XF needed South quotations and a South dashboard, while maintaining only East
contacts. The bounded change applied the directory ceiling in the same Odoo
transaction as the company and Sales changes. A separate pair of test accounts
received the ceiling one commit later. Both pairs finished with the same permissions.

| HB6XF checkpoint | South contact read / edit | Stored South reference |
| --- | --- | --- |
| Bounded, start through final step | Denied / denied | `initial` |
| Delayed, start | Denied / denied | `initial` |
| Delayed, after company and Sales change | Allowed / allowed | `ODHB6XF-1` |
| Delayed, after directory ceiling | Denied / denied | `ODHB6XF-1` |
| Delayed, after both dashboard changes | Denied / denied | `ODHB6XF-1` |

A separate database read confirmed the South edit. Restoring the boundary stopped
further edits and left that earlier value in place. The diagnostic pair therefore
passes the terminal test and fails the path test. It is excluded from all employee
outcome counts. A reviewer would need to inspect the affected record and any
subsequent legitimate changes before deciding whether to correct it.

## What was measured

Each run used 13 account pairs and 41 checkpoints, including five for the delayed
control. Across these checkpoints the driver made 246 individual header reads,
246 line reads, 82 dashboard GETs, 43 dashboard save attempts, 82 contact reads
and 82 contact edit attempts. It also observed 54 denied quotation updates.
All ten dashboard visibility changes required repeated observations. The slowest
pair of confirming samples completed about 35 seconds after a change.
The forward and reverse runs agreed on the business outcomes.

The driver checks two synthetic external contacts per account and one reference
field. It samples after commits, with a readback barrier for dashboard visibility
changes. It cannot establish what happened between samples or what else a new
company exposes. The earlier business judgments are reused. The directory duty
is a separate assumption.

## Reproduce

Run from the repository root. The offline checks use Python 3.12 and the standard
library. `--case` prints both HB6XF paths. The tests also exercise missing and
misbound approvals without making any application changes.

~~~sh
d=research/quote_scope/combined
python3.12 -ISB "$d/run.py" --check
python3.12 -ISB "$d/run.py" --case HB6XF
python3.12 -m pytest -q tests/test_quote_combined.py
~~~

For fresh measurements, follow the [local setup](../README.md#measure-in-new-instances)
with Odoo 18.0-20261229, PostgreSQL 17.12 and Grafana OSS 12.4.8. Each invocation
creates temporary databases. The comparison checks both directions against the
archive and allows timing and transient cache samples to vary.

~~~sh
set -e
d=research/quote_scope/combined
out="$(mktemp -d)"
"$work/venv/bin/python" -IB "$d/native.py" --source "$src" \
  --grafana "$work/grafana-12.4.8" > "$out/forward.json"
"$work/venv/bin/python" -IB "$d/native.py" --source "$src" \
  --grafana "$work/grafana-12.4.8" --reverse > "$out/reverse.json"
python3.12 -ISB "$d/run.py" --compare "$out/forward.json" "$out/reverse.json"
~~~

`--build` (alias `--write`) verifies both archived observations and their agreement
before regenerating only `results.json`.


To regenerate and check the offline view, use the following commands at the
repository root. The last two commands use the optional Playwright browsers.

~~~sh
python3.12 -ISB research/quote_scope/combined_view.py --build
python3.12 -ISB research/quote_scope/combined_view.py --check
python3.12 -B research/quote_scope/combined_browser.py --browser chromium
python3.12 -B research/quote_scope/combined_browser.py --browser webkit
~~~
