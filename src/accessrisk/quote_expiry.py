"""A one-step, read-only exit planner for temporary South quotation cover.

Inputs are authoritative, already reconciled snapshots. A decision is valid only for
the state named on it. This module has no Odoo/Grafana write or credential interface.
A local digest detects changes. It is neither a signature nor a cross-service lock.
"""

import re

from .quote_scope import fingerprint
from .term_review import check, day, identifier, keys, sequence

REVIEWERS = ("workflow", "dashboards", "company")
SOUTH = {"B.self", "B.pool", "B.view"}
SUPPORTED = {"acting": SOUTH, "report": {"B.view"}, "intake": {"B.self", "B.pool"}}


def _facts(grant, sheet, today):
    keys(grant, "subject ticket start until plan_sha256")
    identifier(grant["subject"])
    identifier(grant["ticket"])
    check(
        type(grant["plan_sha256"]) is str and re.fullmatch("[a-f0-9]{64}", grant["plan_sha256"]),
        "Expected the digest of an approved package",
    )
    check(day(grant["start"]) < day(grant["until"]), "Invalid temporary grant")
    keys(sheet, "as_of subject grant_sha256 revision membership confirmed tickets")
    check(type(sheet["revision"]) is int and sheet["revision"] > 0, "Expected a revision")
    check(sheet["membership"] in ("release", "retain", "unknown"), "Unknown company disposition")
    date = day(today)
    if (
        grant["subject"] != sheet["subject"]
        or sheet["grant_sha256"] != fingerprint(grant)
        or day(sheet["as_of"]) != date
        or date < day(grant["start"])
    ):
        return "binding", None
    owners = sheet["confirmed"]
    keys(owners, "workflow dashboards company")
    check(all(type(v) is bool for v in owners.values()), "Expected explicit decisions")
    if not all(owners.values()) or sheet["membership"] == "unknown":
        return "approval", None
    seen = set()
    required = set()
    for entry in sequence(sheet["tickets"], 16):
        keys(entry, "id task area start end state")
        code = identifier(entry["id"])
        check(code not in seen, "Duplicate purpose")
        seen.add(code)
        identifier(entry["task"])
        check(entry["area"] in ("A", "B"), "Unknown region")
        check(
            entry["state"] in ("cancelled", "declined", "pending", "approved"),
            "Unknown task status",
        )
        start, end = day(entry["start"]), day(entry["end"])
        check(start < end, "Invalid purpose interval")
        if code == grant["ticket"] and (
            entry["task"] != "acting"
            or entry["area"] != "B"
            or entry["start"] != grant["start"]
            or end < day(grant["until"])
            or entry["state"] != "approved"
        ):
            return "lease", None
        if entry["state"] != "approved" or not start <= date < end:
            continue
        if entry["area"] != "B" or entry["task"] not in SUPPORTED:
            return "outside", None
        required.update(SUPPORTED[entry["task"]])
    if grant["ticket"] not in seen:
        return "lease", None
    return None, required


def account(sales, companies, mask):
    return {"sales": sales, "companies": companies, "mask": mask}


def next_step(grant, sheet, state, *, today, previous=None):
    """Reconcile one observed prefix with the newest release sheet.

    The supported starting package is a read-only South intake and one South viewer
    team. This path never grants access. Other states and owners need a fresh review.
    previous is the last confirmed decision, supplied by the caller's trusted journal.
    """
    reason, required = _facts(grant, sheet, today)
    keys(state, "sales companies mask")
    check(type(state["mask"]) is int and 0 <= state["mask"] < 32, "Invalid source inventory")
    descriptor = {
        "grant": fingerprint(grant),
        "revision": sheet["revision"],
        "facts": fingerprint(sheet),
        "before": dict(state),
    }

    def reply(status, why, *, system=None, target=None):
        return {**descriptor, "status": status, "why": why, "system": system, "after": target}

    if reason:
        return reply("hold", reason)
    if previous is not None:
        keys(previous, "grant revision facts before status why system after")
        check(type(previous["revision"]) is int and previous["revision"] > 0, "Invalid journal")
        if previous["grant"] != descriptor["grant"] or previous["status"] != "step":
            return reply("hold", "journal")
        if previous["revision"] > sheet["revision"] or (
            previous["revision"] == sheet["revision"] and previous["facts"] != descriptor["facts"]
        ):
            return reply("hold", "revision")
        if fingerprint(previous["after"]) != fingerprint(state):
            return reply("hold", "drift")
    quotes = "B.self" in required
    target = account(
        "02" if quotes else "00",
        "AB" if quotes or sheet["membership"] == "retain" else "A",
        2 if "B.view" in required else 0,
    )
    start = account("02", "AB", 2)
    if state == target:
        return reply("done", "active" if state == start else "verified")
    middle = {**target, "mask": 2}
    if state == start and start != middle:
        return reply("step", "scope", system="Odoo", target=middle)
    if state == middle and middle != target:
        if middle != start and previous is None:
            return reply("hold", "journal")
        return reply("step", "viewer", system="Grafana", target=target)
    return reply("hold", "drift")


def still_current(instruction, grant, sheet, state, *, today, previous=None):
    """Re-evaluate immediately before dispatch. Never retry a stale pending step."""
    return (
        type(instruction) is dict
        and instruction.get("status") == "step"
        and fingerprint(next_step(grant, sheet, state, today=today, previous=previous))
        == fingerprint(instruction)
    )
