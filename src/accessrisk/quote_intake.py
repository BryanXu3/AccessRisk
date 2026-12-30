"""Produce a dated handoff for a bounded quotation review from reconciled offline inputs."""

from .quote_scope import check_package, proposals
from .term_review import check, day, identifier, keys, sequence


def review(rows, manifest, model, *, as_of, policy="strict", releases=None):
    """Recompute every proposal before comparing independent release records.

    The two-region calibration is supplied by the caller. Every outcome is advisory.
    There is no branch which makes a directory, company or dashboard change.
    """
    day(as_of)
    batch = proposals(rows, manifest, model, as_of=as_of, optionals=policy)
    plans = {x["id"]: x for x in batch["proposals"]}
    approvals = {}
    references = set()
    if releases is not None:
        keys(releases, "schema as_of approvals")
        check(releases["schema"] == "accessrisk.scope-releases.v1", "Unknown approval format")
        check(releases["as_of"] == as_of, "Reconcile the approval date")
        for record in sequence(releases["approvals"], 300, 0):
            keys(record, "owner issuer reference subject proposal_sha256 issued until approved")
            uid = identifier(record["subject"])
            reference = identifier(record["reference"])
            check(uid in plans and reference not in references, "Unknown subject or reused receipt")
            references.add(reference)
            approvals.setdefault(uid, []).append(record)
    cards = []
    for uid, plan in plans.items():
        pending = check_package(plan, approvals.get(uid, []), as_of)
        before = plan["before"]
        held = set(before["rights"])
        # Distinguish measured exposure from the new work which still lacks access.
        final = plan["actions"][-1] if plan["actions"] else before
        cards.append(
            {
                "id": uid,
                "status": "hold" if pending else "rehearsal_only",
                "missing_decisions": pending,
                "initial_excess": sorted(held - set(plan["allowed"])),
                "unavailable_work": sorted(set(plan["required"]) - held),
                "existing_work_to_preserve": sorted(held & set(plan["required"])),
                "changes_company": final["companies"] != before["companies"],
                "proposed": plan,
            }
        )
    return {
        "schema": "accessrisk.scope-handoff.v1",
        "as_of": as_of,
        "policy": policy,
        "mode": "read_only",
        "check_before_any_change": [
            "Confirm removal of Sales editing and unrelated workflow dependencies.",
            "Reconcile unrelated groups and contact duties, including regional reads and edits.",
            "Recheck company-wide effects, approvals and actual access after each step.",
        ],
        "population": len(rows),
        "outside": batch["outside"],
        "candidates": cards,
    }
