"""Check one unsigned synthetic withdrawal preview locally. No browser or live IAM access."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.governance_batch import _inventory
from accessrisk.governance_intake import SEED
from accessrisk.joint_withdrawal import WithdrawalCatalog
from research.joint_withdrawal import oracle
from research.joint_withdrawal.run import _roster

SCHEMA = "accessrisk/joint-preview/1"
AS_OF = "2026-12-13"
INPUT = "bd948065ba8184887f8a1c1614c209da040ce3b83a7d103e34c8ef6cd3e00da3"
MAX_BYTES = 32 * 1024
LIMIT = "仅验证当前所选条件与合成场景一致。文件没有数字签名，无法证明提交者身份或原始意图。"
USAGE = "用法  python3.12 -ISB scripts/verify_joint_preview.py FILE 或 --check"
KEYS = {
    "schema",
    "synthetic",
    "as_of",
    "input_sha256",
    "employee",
    "days",
    "prior",
    "prior_item_days",
    "source_items",
    "policy_atoms",
    "requested",
    "preserve_optional",
    "conflicts_first",
    "recommended",
}
# Canonical JSON hashes from the shipped JavaScript model's v1 exports, not signatures.
EXAMPLES = (
    (
        "S00014",
        (2, 3),
        False,
        False,
        "d679680f6b2ae8b10a8f9355b7e98e7919d01af2ce5b1f11219df4a30ccfe01c",
    ),
    (
        "S00022",
        (),
        False,
        False,
        "1940ebfd3efdb0090593c3a074da3415fdd7cbc8529e9ec470edd966fea7c4d8",
    ),
    (
        "S00059",
        (3,),
        False,
        True,
        "1fa322926c4191c9e0e40ad5a86e67ed2d95229a186e083297052795d567fff0",
    ),
    (
        "S00059",
        (1, 2, 3),
        True,
        True,
        "8c0c3c82f442c8a74a68346ec35fad21fdef6206370142bd346b0e206fa8c26e",
    ),
    (
        "S00411",
        (2,),
        True,
        False,
        "7e063a947ddb165452ee3e04de7783368b27bf9d6c5c8a6a61eebf0edea2afb4",
    ),
    (
        "S02000",
        (1, 2, 3),
        False,
        False,
        "adafedbaff07997c0656eb8df9ab5f404460e140312c30b43ec01dc3d4d24e75",
    ),
    (
        "S02375",
        (1, 2),
        False,
        False,
        "d94e0376146d3bcd079335d0db81e457c2c9d99b3a02c6ff28c09c1a80f76844",
    ),
)


def _reject(*_):
    raise ValueError("Invalid preview")


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        _reject()
    return result


def _integer(text):
    if text.startswith("-") or len(text) > 8:
        _reject()
    return int(text)


def _encode(value):
    # Type-sensitive equality. Python's ordinary equality equates True and 1.
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _read(path):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_BYTES:
        _reject()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        opened = os.fstat(source.fileno())
        if not os.path.samestat(info, opened) or not stat.S_ISREG(opened.st_mode):
            _reject()
        data = source.read(MAX_BYTES + 1)
    if len(data) != info.st_size:
        _reject()
    return data


@lru_cache(maxsize=1)
def _snapshot():
    records, digest = _roster()
    if digest != INPUT or len(records) != 5000:
        _reject()
    batch = _inventory(records, SEED)
    eligible = {row["id"] for row in batch["people"] if row["evaluated"] is True}
    people = {p["id"]: p for p in records if oracle.exclusion(p) is None}
    if batch["as_of"] != AS_OF or eligible != people.keys() or len(eligible) != 4501:
        _reject()
    catalog = WithdrawalCatalog()
    if catalog.policy_atoms != tuple(map(tuple, batch["policy_atoms"])):
        _reject()
    return people, catalog


def _spans(daily):
    """No future starts in the pinned fixture. Each affected item has one continuous run."""
    by_item = defaultdict(list)
    for day, items in enumerate(daily):
        for item in items:
            by_item[item].append(day)
    for item, days in sorted(by_item.items()):
        if len(days) != days[-1] + 1 - days[0]:
            _reject()
        yield item, days[0], days[-1] + 1


def _windows(daily, indexes):
    groups = defaultdict(list)
    for item, start, end in _spans(daily):
        groups[start, end].append(indexes[item])
    return [
        {"start": start, "end": end, "items": sorted(items)}
        for (start, end), items in sorted(groups.items())
    ]


def _daily_trial(calendar, indexes, selection):
    loss, excess, optional, conflicts = [], [], [], []
    for need, allowed, live, before in calendar:
        after = set().union(*(cells for i, cells in live.items() if i not in selection))
        removed = before - after
        loss.append(removed & need)
        excess.append(removed - allowed)
        optional.append(removed & (allowed - need))
        submit = {r for a, _, r in after if a == "pay_submit"}
        approve = {r for a, _, r in after if a == "pay_approve"}
        conflicts.append(submit & approve)
    return {
        "remove": list(selection),
        "impact": _windows(loss, indexes),
        "outside_removed": _windows(excess, indexes),
        "optional_lost": _windows(optional, indexes),
        "remaining_conflicts": [
            {"region": r, "start": start, "end": end} for r, start, end in _spans(conflicts)
        ],
        "lost_item_days": sum(map(len, loss)),
        "outside_removed_item_days": sum(map(len, excess)),
        "optional_lost_item_days": sum(map(len, optional)),
        "remaining_conflict_region_days": sum(map(len, conflicts)),
    }


def _replay(employee, ids, preserve, conflicts_first):
    people, catalog = _snapshot()
    if employee not in people:
        _reject()
    person = people[employee]
    review = catalog.prepare(person)
    if not set(ids).issubset(review.sources):
        _reject()
    calendar = list(oracle._calendar(person))
    indexes = {atom: i for i, atom in enumerate(catalog.policy_atoms)}
    prior = [needs - held for needs, _, _, held in calendar]
    sources = [
        {"source": source, "items": sorted(indexes[cell] for cell in cells)}
        for source, cells in sorted(calendar[0][2].items())
    ]
    # Rebuild field and conflict windows from raw grants, separately from the
    # deadline model that chooses the best subset under the submitted switches.
    request = _daily_trial(calendar, indexes, ids)
    plan = review.recommend(
        employee, ids, preserve_optional=preserve, conflicts_first=conflicts_first
    )
    best = _daily_trial(calendar, indexes, plan["remove"])
    for expected, observed in ((review.simulate(employee, ids), request), (plan, best)):
        if any(observed[k] != value for k, value in expected.items()):
            _reject()
    return {
        "schema": SCHEMA,
        "synthetic": True,
        "as_of": AS_OF,
        "input_sha256": INPUT,
        "employee": employee,
        "days": len(calendar),
        "prior": _windows(prior, indexes),
        "prior_item_days": sum(map(len, prior)),
        "source_items": sources,
        "policy_atoms": [list(atom) for atom in catalog.policy_atoms],
        "requested": request,
        "preserve_optional": preserve,
        "conflicts_first": conflicts_first,
        "recommended": best,
    }


def verify(data: bytes) -> dict:
    """Return only the regenerated record. No submitted strings are used for reporting."""
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_BYTES:
        _reject()
    doc = json.loads(
        data.decode("utf-8"),
        object_pairs_hook=_object,
        parse_int=_integer,
        parse_float=_reject,
        parse_constant=_reject,
    )
    if (
        type(doc) is not dict
        or doc.keys() != KEYS
        or doc["schema"] != SCHEMA
        or doc["synthetic"] is not True
        or doc["as_of"] != AS_OF
        or doc["input_sha256"] != INPUT
        or not isinstance(doc["employee"], str)
        or not re.fullmatch(r"S[0-9]{5}", doc["employee"])
        or type(doc["preserve_optional"]) is not bool
        or type(doc["conflicts_first"]) is not bool
    ):
        _reject()
    for key in ("requested", "recommended"):
        trial = doc[key]
        ids = trial.get("remove") if type(trial) is dict else None
        if (
            type(ids) is not list
            or len(ids) > 6
            or any(type(i) is not int or i <= 0 for i in ids)
            or ids != sorted(set(ids))
        ):
            _reject()
    expected = _replay(
        doc["employee"],
        doc["requested"]["remove"],
        doc["preserve_optional"],
        doc["conflicts_first"],
    )
    if _encode(doc) != _encode(expected):
        _reject()
    return expected


def self_check():
    for employee, ids, preserve, conflicts_first, digest in EXAMPLES:
        raw = _encode(_replay(employee, ids, preserve, conflicts_first))
        if hashlib.sha256(raw).hexdigest() != digest:
            _reject()
        verify(raw)


def _selection(ids):
    return "试撤 " + "、".join(f"G{i}" for i in ids) if ids else "保留全部来源"


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if len(args) != 1 or (args[0].startswith("-") and args[0] != "--check"):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        if args[0] == "--check":
            self_check()
            print(f"复核一致，{len(EXAMPLES)} 个内置合成示例通过。")
        else:
            result = verify(_read(args[0]))
            request = result["requested"]
            print(
                f"复核一致，{result['employee']} {_selection(request['remove'])}，"
                f"新增必需缺口 {request['lost_item_days']} 项天，"
                f"建议{_selection(result['recommended']['remove'])}。"
            )
    except (OSError, ValueError, TypeError, LookupError, ArithmeticError, RecursionError):
        # Local paths and input fragments must never appear in diagnostics.
        print("复核未通过。请核对原始 JSON 文件、格式和固定合成快照。", file=sys.stderr)
        return 1
    print(LIMIT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
