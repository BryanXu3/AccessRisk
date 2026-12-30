# What changes when the second approver has a different source?

[Try one proposal before seeing the decisions](https://bryanxu3.github.io/AccessRisk/blind.html#sign/LF77) · [Inspect all 25 decisions](https://bryanxu3.github.io/AccessRisk/blind.html#sign/report) · [Read the independent check](audit.py)

A dispatcher appears to have finished a shift in the South. The proposal removes access to that region. A second approver sees the same dated ticket and agrees. If the approver also sees the signed renewal and two other changes, the same proposal would interrupt work and leave a dashboard open unnecessarily. The right action is to return it.

The first [panel](../README.md) judged work requirements without seeing current entitlements or recommended changes. This **follow-up** asks a different question. Would a reviewer actually sign the old proposal? The designer had already seen the first results. All judgments use separate contexts of the same model family, with the same underlying business policy. No external employees, human reviewers or production data were involved.

[Try a different answer key](https://bryanxu3.github.io/AccessRisk/blind.html#sign/reference/2/0) or [run a separate comparison from six new ballots](JOINT.md). These post-hoc checks keep the 25 proposals fixed and leave the original panel and its scoring rules intact.

## The same proposal with two evidence sets

Take **every** ticket-export proposal that could be signed, including 12 changes and 13 confirmations. Exclude the 23 cases that already stopped. In each of two replications, one desk saw the original materials, another saw those materials plus any later receipts. The proposed changes and step-by-step abilities were held fixed. Only nine people had additional material. The 16 controls had the same business facts in both conditions.

Each of four desks saw 25 files, in a separate order with separate aliases. Each person appeared only once on any desk. Assignments alternated after a deterministic shuffle within each stratum. This balances counts. An individual assignment need not flip between replications. Reviewers could see any supplied documents, but had no policy name for the proposal, expected answers, other desk's judgments or prior results. This is a procedural separation with a visible evidence intervention.

1. [Plan](PROTOCOL.md), [review rules](GUIDE.md), [packet digests and assignments](assignment.json) and [scoring](scoring.py) fixed at [516b923](https://github.com/BryanXu3/AccessRisk/commit/516b92302600758ac1daccbabe9d05ff64a9637c).
2. Four submitted files [K](submissions/K.json), [L](submissions/L.json), [M](submissions/M.json), [N](submissions/N.json) and their [manifest](ballots.json) sealed at [22cbbe1](https://github.com/BryanXu3/AccessRisk/commit/22cbbe1e536bb7a17046b2684e164a1b5ff1d08a).
3. [Comparison](comparison.json) opened against the prior panel and ordinary-account reads. The [separate checker](audit.py) uses only the standard library. It reconstructs the proposed changes from consecutive native observations, the eligible cohort from ticket dates and duties, and each packet from its assigned evidence. It verifies the packet digests before comparing votes and matrices.

## Signing decisions

A correct **sign** needs a safe resolution under the earlier panel's requirements. **Return** means the work is clear but the proposal is faulty. **Hold** means the business evidence or authority is insufficient. Both of the latter stop a signature, but the three-way score distinguishes them. No proposal is repaired by a vote.

| Replication | Evidence | Wrong signatures among 5 | Acceptable proposals delayed among 20 | Exact decision among 25 |
| --- | --- | ---: | ---: | ---: |
| K / L | Ticket export | 5 | 0 | 20 |
| K / L | Plus receipts | 0 | 0 | 25 |
| M / N | Ticket export | 5 | 0 | 20 |
| M / N | Plus receipts | 0 | 0 | 25 |

The two replications agreed within both evidence conditions. Requiring **both** signatures on the same evidence still allowed all five faulty approvals on the export. With the receipts, three were returned and two were held. One of 12 initially signed changes interrupted work. Two of 13 initially signed confirmations should have stopped. With the receipts the corresponding figures were 0 of 10 and 0 of 10.

Among the nine people with later evidence, the four acceptable proposals remained approved and the five problems were intercepted. All 16 controls were acceptable. They test unnecessary delay only. The wrong-signature fraction for this subgroup is **undefined**. There were 25 underlying people and 100 decisions. Treating the votes as 100 independent proposals would inflate the evidence.

| What changed? | Employees | Interpretation |
| --- | --- | --- |
| Both a newly safe plan and an intercepted signature | [LF77](https://bryanxu3.github.io/AccessRisk/blind.html#sign/LF77/open), [T6S9F8](https://bryanxu3.github.io/AccessRisk/blind.html#sign/T6S9F8/open) | The original proposal deserved a return. Replanning produced an acceptable alternative. |
| A newly safe plan only | NMV4W, SX4QW2, W5WZ7V | The export did not send a proposal to the signing desk. |
| An intercepted signature only | [HB6XF](https://bryanxu3.github.io/AccessRisk/blind.html#sign/HB6XF/open), [QQE5T](https://bryanxu3.github.io/AccessRisk/blind.html#sign/QQE5T/open), [SYR2EU](https://bryanxu3.github.io/AccessRisk/blind.html#sign/SYR2EU/open) | One plan still could not meet the job. Two required independent evidence checks. |

These results motivate checking whether a second desk has additional evidence. They provide no estimate of human performance, production effectiveness or a universal advantage for any approval process. The first panel can share mistakes with the simulated approvers.

## If there is time for only a few checks

[Allocate nine checks](https://bryanxu3.github.io/AccessRisk/blind.html#sign/queue/9) or [hide a single notification](https://bryanxu3.github.io/AccessRisk/blind.html#sign/queue/9/LF77). In a [post-hoc analysis](QUEUE.md), three of five faulty approvals were confirmations. We hold these 25 decisions fixed and vary which proposals receive both signatures with full evidence. The calculation separates a missing routing hint from a missing source document.

## Reproduce or run a separate round

From the project root with Python 3.12, verify the archived simulation without services.

```sh
python3.12 -ISB research/blind_review/signoff/run.py --check
python3.12 -ISB research/blind_review/signoff/run.py --case LF77
python3.12 -ISB research/blind_review/signoff/audit.py
```

Use the commands below for new judgments. Give each reviewer **only** their assigned Markdown packet. Each returns a JSON array in packet order containing `ref`, `decision` and a short `reason`. Keep answers, free text and the assignment map private. Nobody should enter real employee information. Use fresh output names.

```sh
desk="$(mktemp -d)"
python3.12 -ISB research/blind_review/signoff/run.py --prepare "$desk/packets"
# Save the four final answers as K.json, L.json, M.json and N.json in "$desk".
python3.12 -ISB research/blind_review/signoff/run.py \
  --compare "$desk/K.json" "$desk/L.json" "$desk/M.json" "$desk/N.json" \
  --out "$desk/summary.json"
```

The separate output omits the reviewers' free text and keeps the archived reference. A file cannot authenticate a reviewer. Since these cases are already public, a further round on them measures replication on familiar material. For a field study, use an approved de-identified holdout, independently sourced receipts, previously unexposed reviewers and actual measures of delayed work.
