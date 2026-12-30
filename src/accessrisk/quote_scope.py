"""Prepare, but never apply, read-only quotation changes for unresolved reviews.

The registered approvals are inputs from an assumed trusted intake. Their exact scope,
lifetime and relation to the request are checked here. A digest binds content, not identity.
Only the separate laboratory knows how to create users or change memberships.
"""

import json
from hashlib import sha256
from itertools import product

from .cross_review import CATALOG, conflicts, ordered, sources
from .receipt_review import review_batch
from .residual_review import triage
from .term_review import check, day, identifier, keys

KINDS = ("self", "pool", "peer")
TIERS = tuple(a + b for a, b in product("0123", repeat=2))
ERP = frozenset(f"{z}.{k}" for z, k in product("AB", KINDS))
BOARD = CATALOG.keys() - ERP
POLICIES = ("strict", "keep")
OWNERS = ("workflow", "dashboards", "company")


def fingerprint(doc):
    raw = json.dumps(
        doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return sha256(raw.encode()).hexdigest()


def coverage(pair, companies):
    """Each digit selects a prefix, independently per company. Zero has no fallback."""
    check(pair in TIERS and companies in ("A", "AB"), "Invalid profile")
    check(companies == "AB" or pair[1] == "0", "Company not in the account")
    return frozenset(
        zone + "." + kind
        for zone, tier in zip("AB", pair, strict=True)
        for kind in KINDS[: int(tier)]
    )


def board_table(model):
    return {m: model["none", "none", "A", m] for m in range(32)}


def _target(required, allowed, before, optionals, model):
    need = required | ((allowed & set(before["rights"])) if optionals == "keep" else set())
    check(not conflicts(need), "Two duties require separate approval")
    old = before["mask"]
    # Minimize the number of effective sources first. Prefer fewer changes, then teams.
    candidates = [
        (mask.bit_count(), (old ^ mask).bit_count(), bool(mask & 16), mask)
        for mask, rights in board_table(model).items()
        if rights == need & BOARD and not mask & ~old & 16
    ]
    firms = before["companies"]
    if any(k.startswith("B.") for k in need & ERP):
        firms = "AB"
    profiles = [
        p for p in TIERS if (firms == "AB" or p[1] == "0") and coverage(p, firms) == need & ERP
    ]
    if not candidates or not profiles:
        return None
    check(len(profiles) == 1, "Ambiguous read scope")
    return profiles[0], firms, min(candidates)[-1]


def _stage(sales, companies, mask, model, change):
    boards = model["none", "none", "A", mask]
    if sales in TIERS:
        quotes = coverage(sales, companies)
    else:
        quotes = model[sales, "none", companies, 0]
    check(boards <= BOARD and quotes <= ERP, "Crossed provider catalogs")
    return {
        "system": change,
        "sales": sales,
        "companies": companies,
        "mask": mask,
        "sources": sources(mask),
        "rights": ordered(boards | quotes),
    }


def _route(model, before, target, required, allowed, preserve):
    """Enumerate orders of the one ERP swap and at most five independent board changes.

    The board rights of A and B are independent. A view can be retained by adding the
    viewer before removing the editor. We do not synthesize temporary permissions.
    """
    best = None
    destination, firms, end_mask = target

    def walk(here, path, cost):
        nonlocal best
        old = set(here["rights"])
        todo = here["mask"] ^ end_mask
        choices = []
        if here["sales"] != destination:
            choices.append(_stage(destination, firms, here["mask"], model, "Odoo"))
        for i in range(5):
            flag = 1 << i
            if todo & flag:
                choices.append(
                    _stage(here["sales"], here["companies"], here["mask"] ^ flag, model, "Grafana")
                )
        if not choices:
            if best is None or cost < best[0]:
                best = (cost, path)
            return
        for stage in choices:
            now = set(stage["rights"])
            if not (preserve | (required & old) <= now and now - allowed <= old - allowed):
                continue
            if not set(conflicts(now)) <= set(conflicts(old)):
                continue
            weights = (len(conflicts(now)), len(required - now), len(now - allowed))
            new_cost = tuple(a + b for a, b in zip(cost, weights, strict=True))
            if best is None or new_cost < best[0]:
                walk(stage, path + [stage], new_cost)

    walk(before, [], (0, 0, 0))
    return best[1] if best else None


def _proposal(row, item, initial, model, optionals):
    sales, finance, companies, mask = initial
    check(sales in {"own", "all"} and finance == "none", "Workflow needs its own review")
    before = _stage(sales, companies, mask, model, "start")
    check(set(before["rights"]) == model[tuple(initial)], "Provider calibration changed")
    required, allowed = set(item["required"]), set(item["allowed"])
    check(required and required <= allowed <= CATALOG.keys(), "Invalid task scope")
    target = _target(required, allowed, before, optionals, model)
    preserve = (allowed if optionals == "keep" else required) & set(before["rights"])
    path = _route(model, before, target, required, allowed, preserve) if target else None
    owners = ["workflow"]
    if path and any(step["system"] == "Grafana" for step in path):
        owners.append("dashboards")
    if path and path[-1]["companies"] != companies:
        owners.append("company")
    proposal = {
        "id": item["id"],
        "as_of": row["as_of"],
        "input_sha256": fingerprint(row),
        "policy": optionals,
        "tickets": item["basis"],
        "required": ordered(required),
        "allowed": ordered(allowed),
        "before": before,
        "owners": owners if path else [],
        "actions": path or [],
        "status": "review" if path else "held",
    }
    return {**proposal, "proposal_sha256": fingerprint(proposal)}


def proposals(rows, manifest, model, *, as_of, optionals="strict"):
    """Only attempt the active, unresolvable Sales subset. Report all other rows separately."""
    check(optionals in POLICIES, "Choose strict minimum or retain held optional rights")
    reviewed = review_batch(rows, manifest, model, as_of=as_of)
    index = {x["id"]: x for x in rows}
    sales_only = [item for item in reviewed if item["before"]["state"][1] == "none"]
    blocked = {x["id"]: x for x in triage(sales_only, model)}
    result = {"proposals": [], "outside": []}
    for decision in reviewed:
        uid = decision["id"]
        initial = decision["before"]["state"]
        if (
            uid in blocked
            and initial[0] in ("own", "all")
            and initial[1] == "none"
            and not blocked[uid]["certificate"]["feasible"]
        ):
            proposal = _proposal(index[uid], blocked[uid], initial, model, optionals)
            result["proposals"].append(proposal)
        else:
            result["outside"].append({"id": uid, "prior": decision["receipts"]["status"]})
    return result


def check_package(plan, approvals, as_of):
    """Require independent purpose-specific release records bound to the complete dated plan.

    A caller must pass a freshly recomputed proposal and its trusted approval collection.
    All-or-nothing at admission: an absent company authorization also holds the Grafana part.
    This check neither authenticates the issuers nor represents an atomic multi-system commit.
    """
    keys(
        plan,
        "id as_of input_sha256 policy tickets required allowed before owners actions status proposal_sha256",
    )
    body = {k: v for k, v in plan.items() if k != "proposal_sha256"}
    check(fingerprint(body) == plan["proposal_sha256"], "Plan changed after review")
    when = day(as_of)
    check(type(approvals) is list, "Expected approval records")
    if plan["status"] != "review" or not plan["actions"]:
        return ["no_path"]
    if day(plan["as_of"]) != when:
        return ["recompute"]
    needed = ["workflow"]
    if any(s["system"] == "Grafana" for s in plan["actions"]):
        needed.append("dashboards")
    if plan["actions"][-1]["companies"] != plan["before"]["companies"]:
        needed.append("company")
    check(needed == plan["owners"], "Unknown or missing approval boundary")
    seen, issuers, references = set(), set(), set()
    unavailable = set()
    for record in approvals:
        keys(record, "owner issuer reference subject proposal_sha256 issued until approved")
        owner = record["owner"]
        issuer = identifier(record["issuer"])
        ref = identifier(record["reference"])
        check(owner in needed and owner not in seen, "Unexpected or duplicate approval")
        check(
            issuer not in issuers and issuer != plan["id"] and ref not in references,
            "Duties overlap",
        )
        check(type(record["approved"]) is bool, "Use explicit decisions")
        start, end = day(record["issued"]), day(record["until"])
        check(start < end, "Invalid approval interval")
        if (
            record["subject"] != plan["id"]
            or record["proposal_sha256"] != plan["proposal_sha256"]
            or not record["approved"]
            or not start <= when < end
        ):
            unavailable.add(owner)
        seen.add(owner)
        issuers.add(issuer)
        references.add(ref)
    return [owner for owner in needed if owner in unavailable or owner not in seen]
