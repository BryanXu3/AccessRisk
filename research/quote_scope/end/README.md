# After the last South shift

[End the shift](https://bryanxu3.github.io/AccessRisk/shift-end.html#closed) · [Restore the old account](https://bryanxu3.github.io/AccessRisk/shift-end.html#restore) · [Approve a report between commits](https://bryanxu3.github.io/AccessRisk/shift-end.html#refresh) · [Protocol](PROTOCOL.md) · [All observations](results.json)

HB6XF had a cancelled East intake assignment, a temporary South assignment and a pending South reporting request. Start at the separately approved South endpoint. The exit review is a new decision. Restoring a snapshot would reopen the two East quotation reads tied to the cancelled assignment **and** an East board with no active basis.

| Alternative | Last observed state |
| --- | --- |
| Last active day or approved renewal | The same two South quotation reads and board remain. |
| Confirmed expiry | No quotations or board. Only the original company membership remains. |
| Reporting approval | Keep just the South board. The report does not need South ERP membership. |
| Other work needs company B | Both companies remain. Neither quote nor board is needed. |
| Missing company decision | Hold the whole operation with all three existing permissions still effective. |
| Resume on unchanged facts | Recheck the committed ERP change. Complete only the remaining board action. |
| New approval during interruption | Reject the pending removal. Keep the newly justified South board. |
| Another direct source appears | Hold with both viewing paths still present. |
| Old account control | Three unsupported East abilities reappear. |

The [one-step planner](../../../src/accessrisk/quote_expiry.py) binds a decision to the grant, dated review, evidence revision and observed account state. An intermediate step needs a matching confirmed journal entry. The caller supplies trusted snapshots and an authoritative ledger. A digest detects a change to a record, without authenticating its author. A new duty outside the small supported set goes to a separate review.

The [forward](forward.json) and [reverse](reverse.json) runs agree. Per run there are ten independent branches for **one person**, seven settled decisions including two unchanged, two holds and one intentionally wrong comparison. There are 23 committed checkpoints plus three fresh interrupted reads, giving 156 individual header and 156 detail reads per run. The interruption is controlled between commits. The code re-evaluates a terminal state without dispatching another mutation. Neither distributed atomicity, a real network outage nor exactly-once execution was tested. For the additional contact role see the [separate experiment](../contacts/README.md).

~~~sh
python3.12 -ISB research/quote_scope/end/run.py --check
python3.12 -ISB research/quote_scope/end/run.py --case refresh
~~~

Run these commands from the repository root. The [native instructions](../README.md#measure-in-new-instances) start fresh local application instances.
