# Can a second operator safely finish an interrupted plan?

A South sales assignment ends. The approved plan says to limit quotations to East and then leave the South dashboard team. On the day of the change, a colleague may have carried out the first step, a new duty may have arrived, or an administrator may have replaced a team grant with a direct grant. All three events require different decisions.

The approvals here are **same-day synthetic records**. The handoff occurs during that day. A genuinely older approval must be reviewed again under the [date check](../../../src/accessrisk/term_guard.py). The [calendar replay](../README.md) is a separate experiment.

| Matched case | What changed before handoff | Continue both old entries | Recheck before continuing | After separate approval, if needed |
| --- | --- | --- | --- | --- |
| [T05](https://bryanxu3.github.io/AccessRisk/term.html#T05/0) | East-only company scope already applied | Repeats one change and reaches the correct endpoint | Missing receipt holds. With the receipt, only leave the South team | No new approval needed in this fixture |
| [T06](https://bryanxu3.github.io/AccessRisk/term.html#T06/0) | A new ticket W63 requires the South dashboard | One required dashboard lost | Pause. Two South quotation reads remain beyond the new duty | Limit companies to East. Keep the South dashboard |
| [T07](https://bryanxu3.github.io/AccessRisk/term.html#T07/0) | A direct view replaces team membership | The dashboard still opens | Pause. Two quotation reads and one dashboard remain beyond the new duty | Limit companies to East. Remove the direct grant |

A pause prevents the wrong operation but leaves existing grants in place. T06 and T07 have **five excess employee–permission pairs while waiting**. The experiment neither sets an approval deadline nor measures human turnaround. After the separate approvals, the same employee accounts have all required reads and no extra rights within the ten modeled capabilities.

## Inspect without starting a service

Run from the repository root with Python 3.12. The verifier reconstructs the input from observed grants, feeds it through the real local importer and compares the resulting decisions, receipt trail and ordinary-account reads.

```sh
python3.12 -ISB research/term_review/handoff_lab/run.py --check
python3.12 -ISB research/term_review/handoff_lab/run.py --compare research/term_review/handoff_lab/repeat.json
python3.12 -ISB research/term_review/handoff_lab/run.py --case T06
```

To inspect the actual transfer format, export the reference observations into a fresh directory. Each batch includes four UTF-8 CSV files and an expected inventory. Compare the approval with the later employee record and the individual handoff file.

```sh
work=$(mktemp -d)
python3.12 -ISB research/term_review/handoff_lab/run.py --export "$work/transfer"
for id in T05 T06 T07; do
  python3.12 -ISB research/term_review/run.py \
    --input "$work/transfer/revisit" --approved "$work/transfer/approved" \
    --handoff "$work/transfer/$id.json"
done
```

Expect `partial` with one proposed step for T05 and `stale` without a step for T06 and T07. Try deleting the first receipt in the exported T05 history while leaving its current step at 1. A repeat must give `hold`. The exported files are synthetic. Never paste employee records into issues or commit private inputs.

## What was measured

[The runner](native.py) seeds three pairs of distinct accounts on Odoo Community Sales 18.0-20261229, PostgreSQL 17.12 and Grafana OSS 12.4.8. Each pair starts with matching duties and capabilities. Subjects T05–T07 follow the review. Subjects U05–U07 attempt the old sheet under the same changes. These labels identify fixtures only.

1. At each checkpoint, read the lab user’s allowed companies and relevant sales groups, and the dashboard team and direct grant sources. Check identity before associating the two inventories. Recheck grants after the observations. A fresh Odoo client searches and attempts six individual quotation reads, including peer quotations. Grafana search, dashboard open and save checks use the ordinary account and blank lab dashboards.
2. [Normalize the records](snapshots.py). The [earlier](../handoffs/approved.json) and [current](../roster.json) HR inputs supply jobs, aliases and tickets. The ERP and dashboard extracts come from observations. An independent [approval fixture](../handoffs) pins the originally authorized sequence. It is never manufactured from the new recommendation.
3. The old sheet contains six entries across three controls. Four change grants. One repeats the company scope and one finds the team already absent. Only one old step remains eligible for the reviewed accounts. Three further steps require [new approvals](reapproved.json). These counts exclude setup, the original interruption, the source substitution and any sampling requests.
4. Four removals per run need a visibility trace. The first search still listed South in each, while opening returned 403. Require two consecutive observations in which search and direct open both match. An ambiguous response, inconsistent identity, wrong source or missing final observation fails verification. See [the observation protocol](../observations.py).
5. [The checker](audit.py) independently requires the expected alias, configuration, read sets and operation order at every checkpoint. It also derives the required duties independently for the three fixtures. Both runs agree on all 26 checkpoints and all ten recorded decisions. The 26 include six starting states, two acknowledgements, six handoffs, three intermediate controls, six endpoints before reapproval and three later checks.

| Fresh instance | Odoo searches | Individual quotation reads | Grafana requests including setup and probes | Elapsed time |
| --- | ---: | ---: | ---: | ---: |
| [First capture](observed.json) | 26 | 156 | 593 | 90.10 s |
| [Repeat](repeat.json) | 26 | 156 | 596 | 89.56 s |

Times include setup, sampling waits and shutdown on the test host. They exclude package download, extraction, identity mapping and policy design. Request counts can vary as interface readings settle. The figures do not estimate enterprise deployment costs or incident rates.

## Run on disposable instances

Follow the [setup steps](../../paired_review/README.md#reproduce-on-disposable-instances) through extraction. Keep the indicated environment, versioned archives and local PostgreSQL binaries. The runner accepts installation directories only. It cannot target a running installation.

```sh
"$work/venv/bin/python" -IB research/term_review/handoff_lab/native.py \
  --source "$src" --grafana "$work/grafana-12.4.8" > "$work/handoff.json"
python3.12 -ISB research/term_review/handoff_lab/run.py --compare "$work/handoff.json"
```

The interruption is a staged boundary between steps, with both lab services running. No crash recovery, cross-service transaction, concurrent administrator or persistent approval authority is modeled. Only a small set of sales reads and dashboard operations is observed. Real company restrictions can affect other modules. A real operator would need to check those dependencies, obtain an authentic approval, keep a complete inventory and re-read before any write. The normal review CLI never sends changes.
