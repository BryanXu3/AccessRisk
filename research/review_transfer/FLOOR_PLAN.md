# Exploratory follow-up on queue allocation

Written after inspecting all five primary rankings and the primary seed's
support breakdown, before evaluating the rule below. The primary study stays
fixed at results.json SHA-256
`171b2b744e43864a13ab68df78d194bb3a6cfc18833f06118c63c7384e5d5c08`.
The encoded ranker spent just 387 of 3,276 slots on 9,042 requests without
department × role history. Does protecting a share of the queue help this
group, and what happens to the rest of the queue?

Use the same **both** cells, scores and quotas at every seed and budget in
[the original plan](PROTOCOL.md). Keep all four rankers and change only slot
allocation. In a cell of N test requests with q slots and U requests lacking
department × role history, require at least **ceil(q U / N)** slots for those
U requests. Rounding up gives this group at least the cell's average review
rate when U is positive. More slots are allowed. This is a one-sided floor
based on the availability of history, with no threshold fitted to outcomes.

First rank as before with uniform random ordering of tied scores. If the
unconstrained queue gives the group k slots, take its top max(k, floor)
requests and fill the rest with the highest-ranked supported requests.
This changes as few seats as possible for that ordering. No labels influence
membership. Evaluate the expectation exactly. When r slots remain in a tie
containing *a* unsupported and *b* supported requests, the probability that j
unsupported requests enter is

`choose(a, j) × choose(b, r − j) / choose(a + b, r)`.

Condition on this count, add those already above the cutoff, apply the floor,
and compute ordinary tie-adjusted hits within each group at its assigned quota.
Average over j. Check the unconstrained expectation against every corresponding
primary cell. Report total hits, slots and hits without peer history, and the
implied change for requests with history. All five partitions reuse the same
data that motivated the rule. These descriptive trade-offs cannot show whether
a review helped a person, whether past decisions were fair or whether this
allocation would be appropriate in practice.
