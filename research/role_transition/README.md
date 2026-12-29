# Which access should survive a transfer?

A customer service employee moves from east to south. For four days the employee
must finish east orders. The new assignment requires south order status and
customer verification. The old group also permits downloads and access to
unmasked phone numbers.

[The handover case](fixtures.py) has two other east lookup paths. The group
path expires after two days. The direct path can last eight. Removing the
direct path on day zero would look safe until the group expires.

| Review interval | East lookup | South duties | Suggested changes at the start |
| --- | --- | --- | --- |
| Days 0–1 | Direct G2 and fixed group G3 | Orders G5 and customer checks G6 | Release old group G1 and request G5 and G6 |
| Days 2–3 | G2 alone | G5 and G6 | Confirm G3 expired |
| Days 4–7 | None required | G5 and G6 | Release G2 at handover completion |
| Days 8–13 | None required | G5 and G6 | No second release when G2 would have expired |

Adding the new job template to the old grants leaves **174 out-of-scope
permission-days**. Replacing all removable old grants with the template loses
six east order fields for two days. The proposed calendar has no such gap.
It keeps 12 duplicate permission-days because G3 is fixed and G2 cannot be
reopened after release. The planner never changes group definitions, submits
requests, issues grants or approves a cutover.

## Reproduce locally

Run these commands from the repository root with Python 3.12. Each command
reads local files and writes to standard output. The default retail directory
uses an isolated in-memory SQLite fixture. No live IAM connection is needed.

```sh
python3.12 -ISB research/role_transition/run.py --case handover
python3.12 -ISB research/role_transition/run.py --case rotation
python3.12 -ISB research/role_transition/run.py --case reopen
python3.12 -ISB research/role_transition/run.py --check
python3.12 -ISB research/role_transition/build_web.py --check
```

For an editable example, choose a private working directory for the two
JSON files. Use pseudonymous codes and review the output before sharing it.
The report repeats the request and can disclose the access inventory.

```sh
workdir=$(mktemp -d)
python3.12 -ISB research/role_transition/run.py --request handover > "$workdir/request.json"
python3.12 -ISB research/role_transition/run.py --default-catalog > "$workdir/catalog.json"
python3.12 -ISB research/role_transition/run.py --input "$workdir/request.json" --catalog "$workdir/catalog.json"
```

Omit `--catalog` for the retail example. Each input must be a UTF-8 JSON object
in a regular file of at most 512 KiB. The reader rejects duplicate keys, floats,
non-finite values and final-component symlinks. An invalid contract exits with
code 2. A valid report exits with code 0 even when planning is unavailable.
Inspect `status` before using a report. A mismatch in a saved check exits with
code 1. Without arguments the command prints the full synthetic study.
[The web exporter](build_web.py) accepts only the built-in fictional roster.

## What the comparison measures

The seven [web examples](../../web/transition-data.js) include five solvable
requests, one conflicting assignment and one incomplete roster. The table uses
the **same five solvable requests over 51 person-days** in every row. Values
are reproducible in [results.json](results.json). These examples were chosen to
expose specific failure modes. They cannot estimate a real organization's risk.

| Method | Missing | Outside | Optional | Duplicated | Conflict days | Changes | Source-days |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Let current assignments run (`unchanged`) | 302 | 174 | 33 | 60 | 0 | 0 | 56 |
| Add job template to old access (`stack`) | 80 | 256 | 75 | 176 | 10 | 5 | 102 |
| Replace removable old grants with template (`replace`) | 161 | 82 | 42 | 60 | 0 | 10 | 58 |
| Choose each period independently (`greedy`) | 0 | 0 | 0 | 48 | 0 | 16 | 93 |
| Plan the full calendar (`plan`) | 0 | 0 | 0 | 48 | 0 | 15 | 99 |

A permission is an **action, field and region** triple. One such triple on
one day counts once, regardless of how many sources supply it. The first four
metrics count permission-days. Missing means required and absent. Outside means
present beyond the approved ceiling. Optional means present, allowed and
unnecessary for the current tasks. Duplicated counts any triple with at least
two selected sources once per day and can overlap the other measures. Mutual
exclusion counts each conflicting action pair per region per day. Source-days
count selected assignments, including fixed paths. A change is an explicit
addition or early removal of one adjustable source. Scheduled expiry and fixed
starts are free in this accounting.

Two differences matter for the decision.

* In `choice` a single audit group covers all four regions for two days. The
  employee then needs four regional grants. Starting with the four grants
  saves one change over the week while consuming six more source-days.
* In `rotation` the employee switches from initiating to approving payments.
  Adding first would briefly combine incompatible powers. Removing first
  interrupts six reconciliation fields needed on both sides. The steady
  states satisfy policy. A separate colleague must cover the handoff if an
  atomic cutover cannot be demonstrated. In `blocked` the old group remains
  fixed for two extra days, making even the steady states impossible.

## Model and evidence

The [planner](../../src/accessrisk/transfer_plan.py) splits the horizon at
every post or source boundary. Each period combines all active tasks' required
fields and permitted fields, keeping each task's own region. For every set of
active assignments it requires complete coverage, no access outside that
ceiling and no same-region conflict. All fixed assignments must be included.
The same rules can connect separate systems through the action catalog.

The search considers redundant paths because a source that overlaps today can
become tomorrow's only supplier. A held source that was released cannot reappear.
Among prefixes ending in the same selected set, future choices are identical,
so the search keeps the least costly prefix. It orders complete calendars by
optional permission-days, explicit changes, source-days and finally the
sequence of sorted source IDs. The greedy comparison orders the current period
by the same criteria. If it reaches a dead end there is no complete greedy row.

This extends [single-task role selection](../../src/accessrisk/least_privilege.py)
and [scheduled withdrawal](../../src/accessrisk/withdrawal_calendar.py) by
optimizing both additions and removals across changing duties. Optimality is
limited to the supplied catalog, source windows and period boundaries. There
is no estimate of the effort to approve different kinds of changes.

* `optimal` includes a review draft in `methods.plan`. For each method, pair
  `methods.<name>.periods[i]` with `periods[i]`. Field lists index `atoms`
  from zero. `source_atoms` retains each grant's contribution before union.
  The supplied role graph records nested routes and `via` identifies the
  direct or group assignment. Only active assignments can supply a field.
* `feasible` counts legal source sets in isolation. `reachable` counts those
  accessible from a valid prefix. In `reopen` every day is individually
  feasible, but a held dashboard grant must be released in the middle and
  cannot return. In `future` preserving six optional permission-days is the
  only way to fulfill the subsequent dashboard task.
* `infeasible` records a blocking period and reason. Examples include a
  fixed excess, a conflict with mandatory work, missing coverage, an
  overbroad bundle, incompatible alternatives and a prohibited reopening.
  In `bundle` the only export role includes an unapproved customer lookup.
  Issue lists help identify involved sources and fields. They need not be
  minimal explanations.
* `unknown` withholds all methods when evidence is unverified, an active
  field mapping is incomplete, a post exceeds its approval term, or any
  interval has no assigned duty. See `mapping` and `gap`. A known post
  ending beyond the review horizon also blocks the draft, even if it
  starts after that horizon. A missing plan never implies permission to
  revoke everything.
* `limit` also withholds all methods. Bounds are 128 periods, 16 simultaneous
  adjustable sources, 2,048 distinct triples, 65,536 triples times the
  combined number of sources and periods, a cumulative budget of 131,072
  source subsets after filtering and 1,000,000 predecessor comparisons.
  There is no heuristic fallback.

For example, set `horizon` to 2 in the request for `future`. The dashboard
appears optional for those two days, but releasing it would prevent the
next assignment. The `truncated_duties` issue identifies the affected post
IDs at the final boundary and reports `required_horizon` as 5. Review all
known duties together. If the necessary horizon exceeds the 366-day limit,
the handoff needs separate review. The tool does not silently split it.

`overlap_conflicts` flags conflicts introduced only by overlapping the still
live old sources and the new selection. `remove_first_missing` identifies
continuously required fields that could disappear during replacement.
`review_after` lists selected sources whose eligibility extends past the last
modeled day. Confirm actual expiry, renewals, order of changes and independent
approval before relying on any proposed state. Field projections, sessions
and live propagation delays require separate verification.

## Supplying a directory and a request

The [catalog contract](../../src/accessrisk/transfer_catalog.py) accepts
`transition-catalog/1`. Use a revision code and dictionaries of regions,
systems, fields, actions, roles and duties. Codes match
`[A-Za-z][A-Za-z0-9_-]{0,31}`. A field code has two such parts separated by a
dot. Each action declares its system, complete projection and verification
flag. A role can include roles and direct actions. Cycles are invalid.
An approved duty lists independent `needs` and `optional` entries, each with
an action and specific fields. An added system column never automatically
expands a duty. A nationwide duty expands to every registered region.
Conflicts are pairs of distinct action codes.

The catalog allows 16 regions, 32 systems, 256 fields, 64 actions, 64 roles,
64 duties and 64 conflict pairs. Each action has up to 64 fields and each
role may expand to 128 paths. The report binds the supplied catalog with
SHA-256 over compact UTF-8 JSON with sorted object keys, original array order
and unescaped Unicode. This detects changed inputs and cannot attest to their
authenticity.

The request contains six keys. `subject` is a code. `verified` is a Boolean
assertion that the independent records are current and complete. `horizon` is
1–366 days. `posts` and `sources` each accept up to 64 rows. `template` lists
candidate IDs for the copied-job comparisons only.

* Each post has `id`, `duty`, `region`, `start` and `end`. Each source has
  `id`, `role`, `scope`, `via`, `mode`, `start` and `end`. IDs are unique
  within each table. Offsets are integers from −36,500 to 36,500 and use
  half-open intervals `[start, end)`. Day zero is the review date. The
  examples use 2026-12-13. Provide explicit regions or the source scope
  `all`. A historical region does not follow the employee to the new post.
* `via` is `direct` or `group`. Each source ID represents one independently
  controlled assignment. `fixed` follows its recorded window automatically.
  `held` must start by day zero and can be relinquished once. `candidate`
  is eligible only within its window. Each new activation, including a
  return after a break, requires an explicit request. A candidate record
  alone confers no access. A source ending at day zero has already expired.
* The retail directory preserves the original [task terms](../../project-docs/REVIEW_INTAKE.md).
  The full length of each post, including elapsed time, must fit its
  `max_days`. The callback term is one day. The year-end backup term is
  45 days. Its 365-day activity observation cycle cannot lengthen the grant.
  A custom duty can omit `max_days` only when the supplied post window
  already carries an independently verified term. Adjacent records need
  independent authority. The planner cannot approve a renewal.

## Independent replay

[The reference](oracle.py) uses the existing flat retail role matrix,
frozen operation projections and the original duty-owner field lists.
It reconstructs every day, checks every local source subset, and retains
**every valid full itinerary** without dynamic programming. It checks the
selected paths, all replayed methods, per-field differences, cutover
warnings and aggregate costs. A shared mistake in owner policy or a false
inventory claim could still affect both computations.

[Two controlled grids](study.py) exercise 396 configurations of two fictional
subjects. These settings are separate from the seven illustrations. The
reference checked 14,436 local subsets and 15,774 feasible complete calendars.

| Grid | Configurations | Solvable | Other outcomes |
| --- | ---: | ---: | --- |
| 27 three-day job sequences × 3 dashboard controls × 2 old expiries × 2 replacement options | 324 | 258 | 45 unsafe bundles and 21 prohibited reopenings |
| 2 cutover days × 2 regions × 2 maker controls × 3 maker expiries × 3 checker starts | 72 | 34 | 20 missing coverage, 9 conflicts and 9 fixed excesses |

In 38 of the 258 solvable service configurations, the greedy choice reaches
a dead end. In five others the full calendar needs fewer changes at equal
exposure. The fixed [study output](results.json) includes per-example totals
and digests of each grid's reports. Its reference covers the retail fixture.
Custom directories need their own independently reviewed evidence.
