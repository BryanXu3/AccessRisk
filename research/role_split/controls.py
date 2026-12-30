"""Independently score 27 duty panels × 8 change scopes × 64 joint assignments."""

from collections import Counter
from itertools import product

from accessrisk.role_split import select_roles
from accessrisk.term_review import check

ASSIGNMENTS = list(product(("none", "sales", "narrow", "both"), repeat=3))
GROUPS = {"none": [], "sales": ["sales"], "narrow": ["narrow"], "both": ["sales", "narrow"]}


def reference(duties, scope, roles):
    """Express the business answer in words rather than calling the measured model."""
    optional_reads = memberships = changes = 0
    for job, can_change, group in zip(duties, scope, roles, strict=True):
        if group == "none" or (not can_change and group != "sales"):
            return None
        includes_pool = group in {"sales", "both"}
        if (job == "required" and not includes_pool) or (job == "outside" and includes_pool):
            return None
        optional_reads += int(job == "optional" and includes_pool)
        memberships += len(GROUPS[group])
        changes += int(group != "sales")
    return optional_reads, memberships, changes


def controls(catalog):
    counts = Counter()
    for jobs in product(("outside", "optional", "required"), repeat=3):
        for scope in product((False, True), repeat=3):
            counts["panels"] += 1
            people = []
            for i, (duty, eligible) in enumerate(zip(jobs, scope, strict=True)):
                own = ["A.self"]
                both = ["A.self", "A.pool"]
                people.append(
                    {
                        "id": str(i),
                        "erp": f"sales{i}",
                        "required": both if duty == "required" else own,
                        "allowed": own if duty == "outside" else both,
                        "in_scope": eligible,
                        "read_only_confirmed": eligible,
                    }
                )
            choices = []
            for roles in ASSIGNMENTS:
                counts["assignments"] += 1
                score = reference(jobs, scope, roles)
                if score is not None:
                    choices.append((score, roles))
            actual = select_roles(people, catalog)
            counts[actual["status"]] += 1
            if choices:
                best, action = min(choices)
                check(sum(score == best for score, _ in choices) == 1, "Unexpected oracle tie")
                check(
                    actual["status"] == ("review" if best[2] else "unchanged")
                    and not actual["issues"]
                    and [x["to"] for x in actual["proposals"]] == [GROUPS[role] for role in action],
                    "Different assignment from exhaustive oracle",
                )
                counts["feasible"] += 1
            else:
                check(
                    actual["status"] == "hold" and not actual["proposals"] and actual["issues"],
                    "Partial recommendation without authority",
                )
            counts["bulk_feasible"] += int(reference(jobs, scope, ("narrow",) * 3) is not None)
            selected = tuple("narrow" if allowed else "sales" for allowed in scope)
            counts["replace_all_in_scope_feasible"] += int(
                reference(jobs, scope, selected) is not None
            )
    return dict(sorted(counts.items()))
