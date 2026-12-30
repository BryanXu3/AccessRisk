# Twelve quotation desks that the old roles could not fit

[Review the unapproved transfer](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/fixed) · [Check the second job](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/contacts) · [Close the shift](https://bryanxu3.github.io/AccessRisk/shift-end.html#refresh) · [Protocol](PROTOCOL.md) · [Observations](results.json)

A regional dispatcher needs South assigned and unassigned quotations, plus a South dashboard. Their old East duty was cancelled. Changing dashboard teams alone leaves the wrong quotations. Adding South company membership on top of the old role can open *both* queues. What can an operator change without interrupting work?

## What changed

In the [earlier review](../blind_review/README.md), 25 of 37 assessable cases reached an acceptable endpoint. For the remaining **12**, none of 192 combinations of Sales group, companies and dashboard sources met the full requirement. We held the people and business judgments fixed and changed the catalog. This follow-up was designed after seeing the scores. No new blind judgments were collected.

An ordinary Sales role brings editing and other functions. The following comparison assumes a simulated workflow owner confirmed those can be retired, a dashboard owner approved each source change, and primary company A stays in place. Missing company approval holds the *entire* proposal. The planner never issues a live grant.

| Condition, same 12 employees each | Exact or permitted | Excess | Gaps | Optional held | ERP / dashboard changes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial grants | 0 | 35 | 3 | 3 | 0 / 0 |
| Company roster fixed, strict | 11 | 3 | 3 | 0 | 11 / 10 |
| Separate South approval, strict | 12 | 0 | 0 | 0 | 12 / 12 |
| Same approval, retain held options | 12 | 0 | 0 | 3 | 12 / 12 |

An item is one person and one regional ability. The initial 62 comprise 24 required, three allowed but optional and 35 excess. The strict approved arm removes 38, adds three missing ones, and ends with 27 required. The alternative keeps the three optional South queues already held by E2UNZ, HXY3F and PN9J4D. One initial duty conflict was removed in each arm. No held requirement disappeared at a measured checkpoint. Availability between checkpoints is unobserved.

## How to inspect a decision

1. [LY38P](https://bryanxu3.github.io/AccessRisk/scope.html#LY38P/expanded). Read level `12` means East assigned only and South assigned plus unassigned. Each digit is a nested selector from 0 (off) to 3 (including peers). A shared level across companies cannot express this pair.
2. [RCQ7](https://bryanxu3.github.io/AccessRisk/scope.html#RCQ7/expanded/1). Remove the South editor first. An existing direct viewer keeps the dashboard open. The ERP replacement follows. [PVF4FV](https://bryanxu3.github.io/AccessRisk/scope.html#PVF4FV/expanded) needs both viewing sources removed. No proposal adds a direct grant.
3. [HB6XF](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded). Only a separate company decision admits the transfer. Switch company scope and quotation profile `02` in one Odoo transaction. Add the South viewing team before leaving the East team. The two systems commit separately.
4. [Second duty](contacts/README.md). All three ERP implementations reached the quotation target. Only the bounded change preserved contact maintenance for all twelve without silently expanding it.
5. [Run all three checks on the same account](combined/README.md). [Delay the directory limit](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/1) by one commit. Does the earlier contact edit survive after the permissions match?
6. [Schedule whole orders](waves/README.md). With six ERP slots and three dashboard slots, [compare closing six orders with restoring three missing abilities](https://bryanxu3.github.io/AccessRisk/waves.html#expanded/duties/6/3).
7. [End of cover](end/README.md). An old snapshot restores three unsupported East abilities. A new reporting approval between commits can make a pending dashboard removal obsolete.

[The planner](../../src/accessrisk/quote_scope.py) reconstructs work from the roster and a separate receipt manifest. It minimizes the effective source count, then the number of source changes, preferring teams on a tie. It searches orders of one ERP replacement and single-source dashboard steps. It rejects a new excess, a new conflict and the loss of a held requirement. It minimizes accumulated conflicts, missing rights and excess, in that order. [Independent enumeration](independent/summary.json) can reach the strict goal with four reusable regional selectors (A1, B1, B2, B3). Minimizing source toggles alone would use ten changes. The measured plan uses twelve. There is no universal minimum for all objectives.

[The Odoo fixture](roles.py) creates read-only access and conditional global restrictions for draft quotations and their lines. It checks the owner through the parent on lines. A narrower group stacked on the old one leaves an extra record readable. The replacement removes it. The 16 pairs are checked in three active-company contexts. Additional controls cover stacked roles, conflicting selectors, an unmanaged account and a cancelled transaction. This fixture does not certify every field, report, menu or write surface. The main experiment rebuilds groups on a deliberately clean account. **Do not copy that operation onto a real employee account.**

## Run without a service

Run from the repository root, using Python 3.12 and the standard library. The first command prints candidate plans without loading ballots. The scorer also uses an independent reconstruction of the business rubric, with pinned input hashes.

~~~sh
d=research/quote_scope
python3.12 -ISB "$d/run.py" --plan
python3.12 -ISB "$d/run.py" --check
python3.12 -ISB "$d/run.py" --case RCQ7
python3.12 -ISB "$d/contacts/run.py" --check
python3.12 -ISB "$d/end/run.py" --check
python3.12 -ISB "$d/combined_view.py" --check
python3.12 -ISB "$d/waves/run.py" --check
python3.12 -ISB "$d/independent/assess.py" . --check "$d/independent/summary.json"
python3.12 -ISB "$d/independent/audit_capture.py" . "$d/forward.json" "$d/reverse.json"
~~~

**Try a different intake.** The [one-person example](example/cases.json) and its [independent manifest](example/manifest.json) are slices of the original synthetic export. Start without sign-offs. Then supply [three simulated decisions](example/simulated.json). The proposal stays the same. Its status changes from `hold` to `rehearsal_only`. Switch to `--policy keep` to invalidate those approvals even when this employee has no optional right.

~~~sh
d=research/quote_scope/example
python3.12 -ISB scripts/review_quote_scope.py --as-of 2027-03-31 \
  --cases "$d/cases.json" --manifest "$d/manifest.json"
python3.12 -ISB scripts/review_quote_scope.py --as-of 2027-03-31 \
  --cases "$d/cases.json" --manifest "$d/manifest.json" --releases "$d/simulated.json"
~~~

Use only pseudonymous inputs conforming to the [fixed task and job catalog](../../src/accessrisk/receipt_review.py). Bring an independently delivered manifest and already authenticated owner records. The digest binds a dated proposal to its inputs. It cannot establish identity or detect a shared omission. The command prints every candidate and lists out-of-scope records separately. An out-of-scope status is not a clearance. No part of this command writes to a service, validates unrelated roles or authorizes deployment.

## Measure in new instances

Follow [isolated setup](../paired_review/README.md#reproduce-on-disposable-instances) through extraction. Use the pinned Odoo 18.0-20261229 and Grafana OSS 12.4.8 sources, PostgreSQL 17.12 tools on PATH, and a non-root user. The three drivers accept local artifacts only. Each creates fresh temporary applications. No existing employee directory, database or API token is needed.

~~~sh
set -e
out="$(mktemp -d)"
d=research/quote_scope
for order in forward reverse
do
  set --
  if [ "$order" = reverse ]; then set -- --reverse; fi
  "$work/venv/bin/python" -IB "$d/native.py" --source "$src" \
    --grafana "$work/grafana-12.4.8" "$@" > "$out/$order.json"
  "$work/venv/bin/python" -IB "$d/end/native.py" --source "$src" \
    --grafana "$work/grafana-12.4.8" "$@" > "$out/end-$order.json"
  "$work/venv/bin/python" -IB "$d/contacts/native.py" --source "$src" \
    "$@" > "$out/contact-$order.json"
done
python3.12 -ISB "$d/run.py" --compare "$out/forward.json" "$out/reverse.json"
python3.12 -ISB "$d/end/run.py" --compare "$out/end-forward.json" "$out/end-reverse.json"
python3.12 -ISB "$d/contacts/run.py" --compare "$out/contact-forward.json" "$out/contact-reverse.json"
~~~

Each [forward](forward.json) and [reverse](reverse.json) main run used 36 accounts per system and 105 stable checkpoints. Quotation headers and lines had 630 individual reads each. On 66 checkpoints using the new role, one update on a visible header and one on its line were denied. Two dashboards per checkpoint yielded 210 individual GETs and 107 save attempts on readable dashboards. Each of the 20 visibility withdrawals was still listed on first sampling while opening returned 403. Both additions initially returned 404. Two matching list and GET samples were required before continuing. The slowest archived confirmation took about 35 seconds. That interval is neither a measured access window nor a service guarantee.

The separate company decision, second duty and exit scenarios are simulated. The two historical ballots came from isolated contexts of the same model family. No human adjudication or production accuracy estimate is claimed.
