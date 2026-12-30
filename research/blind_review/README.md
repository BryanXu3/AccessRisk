# What should stay open at the start of a shift?

A regional dispatcher has a renewal in one system and a cancellation in another. Reducing the employee’s region looks reasonable in yesterday’s ticket export. It also removes two quotation reads the employee still needs.

[Inspect LF77](https://bryanxu3.github.io/AccessRisk/blind.html#LF77) · [Read the comparison](https://bryanxu3.github.io/AccessRisk/blind.html#study) · [Run a separate review](#run-a-separate-review) · [Reproduce the observations](#reproduce-the-observations)

This is a simulated business panel and a real software replay. It uses fictional people, quotes, approvals and dashboards. Two reviewers from the **same model family** worked in separate contexts. No human panel or live company took part. The results describe this casebook only.

**Would a second signature catch the error?** [Try signing the original proposal](https://bryanxu3.github.io/AccessRisk/blind.html#sign/LF77) with and without the later evidence. In a [separate simulated exercise](signoff/README.md), two signatures on the same export still let all five faulty proposals through. Supplying receipts led to three returns and two holds. No additional employees were introduced.

## How the comparison was kept separate

| Before opening the scores | Public record |
| --- | --- |
| Specify the study, the business rules and the pre-existing planner | [Protocol](PROTOCOL.md) and [policy](RUBRIC.md) at [91394b8](https://github.com/BryanXu3/AccessRisk/commit/91394b8c1e99d046270e7c15d44b83a815ab0f5e) |
| Freeze the 48 cases, receipt adapter, predicted paths and both permutations of the business-only forms | [Design](design.py), [manifest](lock.json) at [aad8ec2](https://github.com/BryanXu3/AccessRisk/commit/aad8ec2794195858f997ef1047d96bcb5b078e28) |
| Specify how to score the panel and check technical observations | [Scoring](../../src/accessrisk/business_panel.py) and [measurement](measure.py) at [1199af5](https://github.com/BryanXu3/AccessRisk/commit/1199af576bc6fb449c3f549e04a9299b1ebdd6cf) |
| Seal the two judgments before opening the comparison | [A](panel/A.json), [B](panel/B.json), [record](panel/record.json) at [73a0430](https://github.com/BryanXu3/AccessRisk/commit/73a0430e56337a81ef22d95c1a262afa23d4f007) |

A separate author wrote a casebook for six jobs, two regions and eight duties. Each reviewer saw department, job, work description, approvals, changes, identity and confirmation evidence, plus the finance co-review flag. Neither saw grant inventories, inactivity, proposals, scores or the other ballot. The two reviewers agreed on disposition and exact required and optional sets for all 48 people. Disposition κ was 1. Shared rules, common training and deliberately structured cases can all increase agreement. Isolation was by context and instructions. Digests show that material matches an earlier revision. They cannot attest to independent judgment.

Review day is March 31, 2027 in the fictional scenario. An end date is exclusive. Job eligibility limits the duties a person can hold. Only approved active work supports a right. The [adapter](../../src/accessrisk/receipt_review.py) applies signed additions, withdrawals and extensions, checks evidence completeness and then calls the same [planner](../../src/accessrisk/term_review.py) in both arms. A signature is a field in this simulation. No signature verification is claimed.

## What changed on the same people?

Of 48 employees, 37 had assessable requirements, nine needed evidence or joint review and two required a division of duties. A safe resolution needs an explicit match or a plan. Every required right must be present at the end, with no excess or conflicting duty. Every committed step must retain previously held required rights and introduce no new excess or duty conflict. A hold leaves the original access in the denominator.

| [Paired result](results.json) | Export alone | With receipts |
| --- | ---: | ---: |
| Safe resolutions among 37 | 20 | 25 |
| Already matched / adjusted while already compliant / repaired | 10 / 4 / 6 | 10 / 4 / 11 |
| Previously held required rights interrupted, of 76 | 2 | 0 |
| Originally excessive rights remaining, of 56 | 47 | 35 |
| Missing required rights at the end, 8 missing at the start | 6 | 3 |
| Explicit stops among the 11 that needed one | 9 | 11 |

Five cases improved (LF77, NMV4W, SX4QW2, T6S9F8, W5WZ7V), 20 resolved under both, 12 under neither and none regressed on this endpoint. The two interrupted rights belong to **one person**. The three remaining gaps all belong to [HB6XF](https://bryanxu3.github.io/AccessRisk/blind.html#HB6XF/limit). Two unchanged approvals on the export side concerned people who needed to be held. No grant change was needed for those decisions to be wrong. The full file also includes single-reviewer scores.

Two controls help interpret those numbers.

* [Quarterly duty](https://bryanxu3.github.io/AccessRisk/blind.html#XUGD2B). Disabling a whole application after at least 30, 90 or 180 days of inactivity would interrupt 7, 3 or 0 required person–right pairs respectively. None removed any of the 56 original excess pairs here. Unknown inactivity leaves access unchanged. These are offline heuristics.
* [Remove a single receipt](https://bryanxu3.github.io/AccessRisk/blind.html#LF77/missing/XKF2M). There are 28 omission trials for 19 people. In 23 assessable trials, a shared omission reduced resolutions from 13 to 6. It also missed two required holds in the other trials. When the separate manifest remained complete, all 28 discrepancies triggered holds. This detects a missing item at the cost of delaying the entire affected decision. The supplied manifest is generated from the same synthetic source. A production check would need a separately controlled source.

### Can exposure fall while the case stays open?

The following extension was designed **after** reading the panel. It does not change the main score. Across the 12 unresolved cases the [catalog check](../../src/accessrisk/residual_review.py) tries 3 sales groups × 2 company scopes × 32 combinations of dashboard sources, holding finance off. Even this relaxed search cannot satisfy every requirement with no surplus and no duty conflict for any of the 12. This is a limit of this catalog. Other groups or narrower record rules could change the answer.

For [LY38P](https://bryanxu3.github.io/AccessRisk/blind.html#LY38P/limit/sales), keeping personal quotation access also exposes an unassigned queue in the East. Dropping an unnecessary dashboard and reducing the sales role still leaves that queue visible. An [independent path check](audit_relief.py) compares two alternatives from the same start. Both keep companies and finance fixed, preserve held required and optional rights, prohibit growth of effective access and hold a worker who already lacks required access.

| [Exploratory replay](post_panel.json) | People helped | Original excess still present | Still open |
| --- | ---: | ---: | ---: |
| Dashboard changes only | 7 | 27 / 35 | 12 |
| Also allow a narrower sales role | 7 | 25 / 35 | 12 |

The alternatives overlap. Their reductions cannot be added. Even a partial change requires a separate owner decision about other functions, including creating and updating quotations.

### What if the two business reviewers share a mistake?

A shared error on a proposal that both conditions approved changes both scores equally. A shared error on one that only the export approved changes the gap by two. [Explore all 126 count combinations](https://bryanxu3.github.io/AccessRisk/blind.html#sign/reference/2/0) under equal error costs. A separate [six-ballot comparison](signoff/JOINT.md) lets new reviewers disagree without choosing the published panel as their answer key.

## Run a separate review

Use Python 3.12 from the repository root. These commands use bundled evidence only. The first two print results, so keep them away from prospective reviewers.

```sh
python3.12 -ISB research/blind_review/run.py --check
python3.12 -ISB research/blind_review/run.py --case LF77
```

For two new reviewers, choose people who have not seen any answers. Use a private directory outside the checkout and give each person **only** their assigned self-contained HTML file. The Chinese [form guide](form/README.md) explains drafts and exports. Do not send this page, the repository, the other form or model ballots. Enter no personal or employer information.

```sh
workdir="$(mktemp -d)"
python3.12 -ISB research/blind_review/run.py --prepare "$workdir/forms"
ls "$workdir/forms"
# Place the two returned final submissions in "$workdir" before continuing.
python3.12 -ISB research/blind_review/run.py --panel \
  "$workdir/AccessRisk-A-ballot.json" "$workdir/AccessRisk-B-ballot.json" \
  --out "$workdir/comparison.json" --html "$workdir/comparison.html"
```

The [organizer](organizer) checks packet identity and completeness. It reports disagreements separately, omits reviewer prose and keeps the two individual analyses. Keep the original submissions private. A file cannot establish the author's identity or prior knowledge. These are new judgments on public cases. They cannot establish performance on unseen cases.

To try a separate intake, use the two synthetic JSON files as a schema example. Each roster entry binds the date, identity, job, duties, later changes, current roles, sources and application activity. Each manifest entry binds the corresponding receipt count and digest. Output files must be new. This path issues proposals only and never updates the public comparison.

```sh
sample="$(mktemp -d)"
python3.12 -ISB research/blind_review/run.py --example "$sample/input"
python3.12 -ISB research/blind_review/run.py --review \
  "$sample/input/book.json" "$sample/input/receipts.json" \
  --as-of 2027-03-31 --out "$sample/proposals.json"
```

## Reproduce the observations

Follow [isolated setup](../paired_review/README.md#reproduce-on-disposable-instances) through archive extraction. Use the matching trusted Odoo Community 18.0-20261229 and Grafana OSS 12.4.8 distributions, PostgreSQL 17.12 tools on PATH and a non-root user. Each invocation creates temporary local services and synthetic identities. Run the experiments sequentially. Keep the generated observations separate.

```sh
set -e
out="$(mktemp -d)"
for order in forward reverse
do
  set --
  if [ "$order" = reverse ]; then set -- --reverse; fi
  "$work/venv/bin/python" -IB research/blind_review/native.py \
    --source "$src" --grafana "$work/grafana-12.4.8" "$@" > "$out/$order.json"
  python3.12 -ISB research/blind_review/run.py --compare "$out/$order.json"
  "$work/venv/bin/python" -IB research/blind_review/relief.py \
    --source "$src" --grafana "$work/grafana-12.4.8" "$@" > "$out/scope-$order.json"
  python3.12 -ISB research/blind_review/run.py --compare-relief "$out/scope-$order.json"
done
```

Each [forward](observed.json) and [reverse](repeat.json) run uses 96 matched accounts per system. Check 96 starts and 40 committed changes with ordinary accounts. Each of these 136 checkpoints covers an Odoo search, six quotation reads and two dashboard opens. A visible dashboard is tested for saving a tag, with a separate administrative readback. The [scorer](assessment.py) replaces predicted abilities with observed ones. Both runs agreed on all stable rights. For the [forward](relief-forward.json) and [reverse](relief-reverse.json) exploratory runs there are 24 accounts and 41 checkpoints per run.

Timing is diagnostic. On the first sample after 11 removals per main run, the board was listed while opening it returned 403. The single newly granted board initially returned 404. A repeated stable observation can confirm a later state without revealing what happened between probes. These tests cover the chosen quotations and dashboards only. They cannot establish production latency, every side effect of a shared sales group or access to underlying data sources.
