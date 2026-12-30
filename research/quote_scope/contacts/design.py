"""Single-system, second-duty controls. Preserve the previous company roster for contacts."""

from accessrisk.quote_scope import check_package, fingerprint
from accessrisk.term_review import check
from research.quote_scope.design import quotes, schedule

SCHEMA = "accessrisk.contact-scope.v1"
ARMS = ("reset", "patch", "bounded")
CONTACT_GROUP = "base.group_partner_manager"


def cohort(reverse=False):
    people = []
    for row in schedule():
        if row["arm"] != "expanded":
            continue
        pkg = row["plan"]
        check(not check_package(pkg, row["approvals"], pkg["as_of"]), "Missing role approval")
        old = pkg["before"]
        target = pkg["actions"][-1]
        firms = old["companies"]
        check(firms in ("A", "AB") and firms in target["companies"], "Unexpected transfer")
        people.extend(
            {
                "id": row["id"],
                "account": "C" + arm[0] + row["id"],
                "arm": arm,
                "plan": pkg["proposal_sha256"],
                "from": {k: old[k] for k in ("sales", "companies")},
                "to": {k: target[k] for k in ("sales", "companies")},
                "old_quotes": quotes(old),
                "quotes": quotes(target),
                "directory": firms,
                "ceiling": arm == "bounded" and firms != target["companies"],
            }
            for arm in ARMS
        )
    check(len(people) == 36 and len({p["account"] for p in people}) == 36, "Population changed")
    return people[::-1] if reverse else people


def contract(people):
    return fingerprint({"people": people, "group": CONTACT_GROUP, "schema": SCHEMA})
