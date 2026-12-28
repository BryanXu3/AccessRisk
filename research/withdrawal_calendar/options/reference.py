"""Literal daily cross-check. Enumerate every subset before applying any constraints."""

import json
from datetime import timedelta
from itertools import product

from accessrisk.enterprise_fixture import AS_OF
from accessrisk.joint_withdrawal import Ineligible, WithdrawalCatalog
from research.joint_withdrawal import run as joint
from research.withdrawal_calendar import oracle
from research.withdrawal_calendar.oracle import require


def check_legacy(calendar):
    """Check compatibility with joint_withdrawal on its fixed cohort."""
    records, digest = joint._roster()
    study = json.loads(joint.OUTPUT.read_bytes())
    require(digest == study["input_sha256"], "Unexpected legacy roster")
    old = WithdrawalCatalog()
    eligible = decisions = 0
    for record in records:
        try:
            prior = old.prepare(record)
        except Ineligible:
            continue
        review = calendar.prepare(record)
        eligible += 1
        for strict, first in product((False, True), repeat=2):
            flags = {"preserve_optional": strict, "conflicts_first": first}
            expected = prior.recommend(record["id"], **flags)
            actual = review.recommend(record["id"], **flags)
            require(all(actual[k] == v for k, v in expected.items()), "Legacy plan differs")
            decisions += 1
    require(eligible == study["cohort"]["eligible"], "Missing legacy records")
    return {"records": eligible, "decisions": decisions}


def _first_window(rows, index):
    """Read the first day with a loss, then follow each of its fields to restoration."""
    start = next((i for i, row in enumerate(rows) if row), None)
    if start is None:
        return None
    ends = {
        field: next((i for i in range(start + 1, len(rows)) if field not in rows[i]), len(rows))
        for field in rows[start]
    }
    end = min(ends.values())
    atoms = sorted(field for field, stop in ends.items() if end == stop)
    return {
        "start": start,
        "end": end,
        "items": [index[a] for a in atoms],
        "from": (AS_OF + timedelta(days=start)).isoformat(),
        "until_exclusive": (AS_OF + timedelta(days=end)).isoformat(),
        "atoms": [list(a) for a in atoms],
    }


def _ledger(days, ids):
    remaining = [
        set().union(*(rights for source, rights in live if source not in ids))
        for _, _, live, _ in days
    ]
    gaps, retained, excess, conflicts = 0, 0, 0, 0
    for after, (need, allowed, _, original) in zip(remaining, days, strict=True):
        gaps += len((need & original) - after)
        retained += len((after & allowed) - need)
        excess += len(after - allowed)
        conflicts += oracle._conflicts(after)
    return remaining, gaps, retained, excess, conflicts


def _check(options, pool, days, ledger, index):
    strict, first = options["preserve_optional"], options["conflicts_first"]
    before = ledger[()]
    scores = {}
    for ids, (_, gaps, optional, excess, conflicts) in ledger.items():
        if not set(ids) <= set(pool) or gaps or (strict and optional != before[2]):
            continue
        # Minimize remaining exposure and maximize remaining approved optional rights.
        scores[ids] = (conflicts if first else 0, excess, -optional, len(pool) - len(ids))

    def rank(ids):
        return scores[ids], ids

    pick = min(scores, key=rank)
    require(tuple(options["recommended"]["remove"]) == pick, "Wrong recommendation")
    require(options["feasible_count"] == len(scores), "Wrong feasible count")
    tied = sum(score == scores[pick] for score in scores.values())
    require(options["optimal_count"] == tied, "Wrong tie count")
    retained = options["retained"]
    require([r["source"] for r in retained] == sorted(set(pool) - set(pick)), "Retention list")
    for row in retained:
        source = row["source"]
        alternative = min((ids for ids in scores if source in ids), key=rank, default=None)
        if alternative is None:
            reason = "required" if ledger[(source,)][1] else "protected_optional"
            root = ()
            require(row["alternative"] is None, "Infeasible alternative")
        else:
            reason = "ranking"
            root = pick
            _, _, optional, excess, conflicts = ledger[alternative]
            diff = next(
                (
                    name
                    for name, a, b in zip(
                        ("conflicts", "outside", "optional", "count"),
                        scores[pick],
                        scores[alternative],
                        strict=True,
                    )
                    if a != b
                ),
                "tie",
            )
            require(
                row["alternative"]
                == {
                    "remove": list(alternative),
                    "remaining_conflict_region_days": conflicts,
                    "outside_removed_item_days": before[3] - excess,
                    "optional_lost_item_days": before[2] - optional,
                    "difference": diff,
                },
                "Wrong forced choice or cost",
            )

        against = tuple(sorted((*root, source)))
        require(row["reason"] == reason and row["against"] == list(against), "Wrong reason")
        required_change, optional_change = [], []
        for day, (need, allowed, _, _) in enumerate(days):
            change = ledger[root][0][day] - ledger[against][0][day]
            required_change.append(change & need)
            optional_change.append(change & (allowed - need))
        if any(required_change):
            expected = {"kind": "required", **_first_window(required_change, index)}
        else:
            require(any(optional_change), "Retained source has no marginal loss")
            expected = {"kind": "optional", **_first_window(optional_change, index)}
        require(row["evidence"] == expected, "Wrong field, region or interval")


def check_record(catalog, record, totals):
    review = catalog.prepare(record)
    daily = oracle.daily(record)
    base = review.baseline()
    oracle.check_baseline(record, daily, catalog.policy_atoms, base)
    index = {atom: i for i, atom in enumerate(catalog.policy_atoms)}
    sources = sorted({source for _, _, rows, _ in daily for source, _ in rows})
    ledger, trials = {}, {}
    for bits in product((0, 1), repeat=len(sources)):
        ids = tuple(i for i, selected in zip(sources, bits, strict=True) if selected)
        ledger[ids] = _ledger(daily, ids)
        trials[ids] = review.simulate(record["id"], ids)
        oracle.check_trial(daily, catalog.policy_atoms, ids, trials[ids])
    totals.update(records=1, subsets=len(ledger))
    for pool in ledger:
        for strict, first in product((False, True), repeat=2):
            result = review.explain(
                record["id"], pool, preserve_optional=strict, conflicts_first=first
            )
            require(
                result["id"] == record["id"]
                and result["candidates"] == list(pool)
                and result["fixed"] == sorted(set(sources) - set(pool))
                and result["prior"] == base["prior"]
                and result["prior_item_days"] == base["prior_item_days"]
                and result["preserve_optional"] is strict
                and result["conflicts_first"] is first,
                "Context, switches or pre-existing gaps changed",
            )
            _check(result, pool, daily, ledger, index)
            chosen = result["recommended"]
            require(chosen == trials[tuple(chosen["remove"])], "Trial fields changed")
            totals.update(
                decisions=1,
                witnesses=len(result["retained"]),
                tied_decisions=int(result["optimal_count"] > 1),
            )
            for row in result["retained"]:
                if row["alternative"] is not None:
                    totals.update(
                        alternatives=1, equivalent=int(row["alternative"]["difference"] == "tie")
                    )
