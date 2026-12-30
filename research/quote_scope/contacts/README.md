# A correct quotation role can still break a second job

[Compare the three implementations](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/contacts) · [Design](PROTOCOL.md) · [Per-person results](results.json) · [First run](forward.json) · [Reverse run](reverse.json)

The main study starts with clean Sales accounts. Here every employee also maintains company contacts through `base.group_partner_manager`. The directory owner wants that scope unchanged when the quotation assignment changes. These are new synthetic duties, separate from the original review.

| Change to the account | Quotation target | Missing contact edits | Extra contact reads / edits | Both duties exact |
| --- | ---: | ---: | ---: | ---: |
| Reset all groups to the clean fixture | 12/12 | 21 | 1 / 0 | 0/12 |
| Retain directory group at company change | 12/12 | 0 | 1 / 1 | 11/12 |
| Also constrain the company-specific directory | 12/12 | 0 | 0 / 0 | 12/12 |

Nine employees originally had two companies and three had one, for 21 employee-region pairs. The reset removes the manager role and every observed directory edit. The targeted change preserves it. But when **HB6XF** joins company B to read quotations, the retained role now includes an extra South contact. This account can both read and change that record. In the last condition an independently approved conditional record rule limits this one account to its original East directory. The existing South quotation duty still works.

[Repeat on the same paired accounts](../combined/README.md) to check every step, including the dashboard changes. The [delayed condition](https://bryanxu3.github.io/AccessRisk/scope.html#HB6XF/expanded/combined/late/1) shows why matching final permissions can conceal a past edit.

The [driver](native.py) provisions a separate account for each employee and arm. It seeds one synthetic external contact per region per account. On both sides of the change an ordinary user searches, reads and attempts an update of the reference field. A separate database check verifies the stored value even after a denial. Each run covers 36 accounts, 72 checkpoints, 144 contact reads and 144 attempted edits. Headers and lines are checked against the same strict regional plan. Only expected Odoo access faults count as denials.

These are isolated Odoo Community 18 Sales experiments with synthetic contacts. They do not exercise dashboard transfers, field masking, other partner relationships, creation, deletion, other modules or every way to open a record. A new company scope still needs an inventory of its other effects. The additional rule is a controlled example for this two-company setup. Use the [full reproduction steps](../README.md#measure-in-new-instances) or check the archives offline from the repository root.

~~~sh
python3.12 -ISB research/quote_scope/contacts/run.py --check
python3.12 -ISB research/quote_scope/contacts/run.py --case HB6XF
~~~
