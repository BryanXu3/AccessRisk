# How much does the audit itself read?

Suppose the approved role is active. Can we verify the same setting while bringing fewer visible values back to the auditor? The [interactive plan](https://bryanxu3.github.io/AccessRisk/governance.html#acceptance/audit~497~6) reads a masked phone suffix and a service value. An alternative needs one visible order identifier.

| Check | Expected observation for 497 |
| --- | --- |
| East · order ID | Visible |
| East · control column | Permission denied |
| South · phone | Zero rows |
| South · state | Zero rows |
| West · case status | Zero rows |
| North · service | Zero rows |

This plan still queries the phone column. If policy prohibits even referencing that column, leave the audit **unresolved**. Settings 465 and 497 agree at all 24 non-phone positions. In the [saved grid](../database/results.json), they disagree over whether the role can query phone at all.

## Reproduce the choice

Run from the repository root with Python 3.12. No database is needed.

```sh
python3.12 -ISB research/grant_reconciliation/audit/minimize.py --check
```

[The enumerator](minimize.py) assigns one bit to each alternative. A check covers an alternative if their recorded answers differ. A set identifies the target when the union of its masks covers every other setting. Count each set once, regardless of execution order.

1. No set of five or fewer checks suffices. Of 376,740 six-check sets, **960** identify the target.
2. Among those, **720** reach the minimum of one visible value on the target.
3. **576** also avoid a visible phone suffix. The example breaks remaining ties by the fixture's region and field order.

This objective counts visible cells on a single approved setting. It does not measure bytes, sensitivity or exposure under a misconfiguration. A query expected to return zero rows could return data under a different grant. Use synthetic records in controlled tests. A live auditor would need independent authority, a way to suppress values at the source and a plan for incomplete observations. The six observations cannot validate the actual phone mask or unmodelled policies.

The fixed-target question is related to [Goldman and Kearns on teaching sets](https://www.cis.upenn.edu/~mkearns/papers/teaching.pdf). Here the examples have three outcomes and the cost depends on the target. No bound for arbitrary policies follows from this finite search.
