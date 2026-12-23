"""Description of historical, anonymized UCI 216 assignments; no employee-level export."""

from __future__ import annotations

import csv
import gzip
import hashlib
import random
import re
import tarfile
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "data/amazon-access-uci/amazon-access-216.zip"
SHA256 = "d493e3378508b7f3141253c421c2267923fd8ca60ea4088afe72b21b8228d224"
MEMBERS = {
    "amzn-anon-access-samples-2.0.csv": 4799319987,
    "amzn-anon-access-samples-history-2.0.csv": 44583050,
}
ATTRS = (
    "PERSON_DEPTNAME",
    "PERSON_JOB_CODE",
    "PERSON_LOCATION",
    "PERSON_MGR_ID",
    "PERSON_BUSINESS_TITLE",
    "PERSON_JOB_FAMILY",
)
SIZE_LIMIT = 360_000


@dataclass(frozen=True, slots=True)
class Assignment:
    attributes: tuple[str, ...]
    held: frozenset[int]


def _binary(block: bytes, count: int) -> bytes:
    # The pinned CSV quotes only its binary indicators in these fixed-width spans.
    # Check framing rather than splitting over one billion cells into individual objects.
    if (
        len(block) != 4 * count
        or block[::4] != b'"' * count
        or block[2::4] != b'"' * count
        or block[3::4] != b"," * count
    ):
        raise ValueError("Assignment indicator layout changed")
    values = block[1::4]
    if values.translate(None, b"01"):
        raise ValueError("Non-binary assignment")
    return values


def decode_row(
    raw: bytes, n_left: int, n_right: int, n_person: int
) -> tuple[list[str], frozenset[int]]:
    line = raw.rstrip(b"\r\n")
    left = 4 * n_left
    end = len(line) - 4 * n_right
    if end <= left or line[end : end + 1] != b",":
        raise ValueError("Malformed assignment row")
    profile = next(csv.reader([line[left:end].decode("ascii")], strict=True))
    if len(profile) != n_person:
        raise ValueError("Unexpected profile width")
    front = _binary(line[:left], n_left)
    back = _binary(line[end + 1 :] + b",", n_right)
    ones = frozenset(m.start() for m in re.finditer(b"1", front + back))
    return profile, ones


def _assignments(stream):
    header = stream.readline(2_000_000).rstrip(b"\r\n").decode("ascii").split(",")
    if len(header) != len(set(header)):
        raise ValueError("Repeated column in snapshot")
    indexes = [i for i, k in enumerate(header) if k.startswith("PERSON_")]
    if not indexes or indexes != list(range(indexes[0], indexes[-1] + 1)):
        raise ValueError("Unrecognized attribute block")
    col = [header[i] for i in indexes]
    positions = [col.index(k) for k in ATTRS]
    id_index = col.index("PERSON_ID")
    names = header[: indexes[0]] + header[indexes[-1] + 1 :]
    families = ("HOST", "PERMGROUP", "SYSTEM_SUPPORT")
    types = [k.rsplit("_", 1)[0] for k in names]
    if set(types) != set(families):
        raise ValueError("Unexpected assignment category")
    people = set()
    records = []
    totals = Counter()
    missing = Counter()
    seen = set()
    while line := stream.readline(SIZE_LIMIT):
        if len(line) >= SIZE_LIMIT:
            raise ValueError("Oversized row")
        attrs, rights = decode_row(line, indexes[0], len(header) - indexes[-1] - 1, len(col))
        key = attrs[id_index]
        if not key or key in people:
            raise ValueError("A distinct anonymous person key is required per row")
        people.add(key)
        profile = tuple(attrs[i] for i in positions)
        missing.update(ATTRS[i] for i, v in enumerate(profile) if not v.strip())
        records.append(Assignment(profile, frozenset(k for k in rights if types[k] == "PERMGROUP")))
        totals.update(types[k] for k in rights)
        seen.update(rights)
    return (
        records,
        people,
        set(names),
        {
            "rows": len(records),
            "columns": len(header),
            "attributes": len(col),
            "families": dict(Counter(types)),
            "assigned": dict(totals),
            "used_columns": len(seen),
            "positive_indicators": sum(totals.values()),
            "empty_groups": sum(not a.held for a in records),
            "distinct": {
                attr: len({r.attributes[i] for r in records}) for i, attr in enumerate(ATTRS)
            },
            "blank_attributes": dict(missing),
        },
    )


def _history(stream, people, names):
    counts = Counter()
    n = overlap = direct = complete = 0
    users = set()
    entries = csv.reader((line.decode("utf-8") for line in stream), strict=True)
    if next(entries) != [
        "ACTION",
        "TARGET_NAME",
        "LOGIN",
        "REQUEST_DATE",
        "AUTHORIZATION_DATE",
    ]:
        raise ValueError("Unexpected event header")
    for action, target, key, request, decision in entries:
        n += 1
        action = action.lower()
        counts[action if action in ("add_access", "remove_access") else "other"] += 1
        users.add(key)
        overlap += key in people
        direct += target in names
        complete += bool(request.strip() and decision.strip())
    return {
        "rows": n,
        "actions": dict(counts),
        "subjects": len(users),
        "subject_matched_rows": overlap,
        "target_matched_rows": direct,
        "both_times_present": complete,
        "matched_subjects": len(users & people),
    }


def load_public(path=ARCHIVE):
    with Path(path).open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != SHA256:
            raise ValueError("Unrecognized public sample; verify the UCI archive checksum")
        file.seek(0)
        records = people = names = facts = None
        with zipfile.ZipFile(file) as source:
            if source.namelist() != ["amzn-anon-access-samples.tgz"]:
                raise ValueError("Unexpected container")
            with (
                source.open(source.namelist()[0]) as block,
                gzip.GzipFile(fileobj=block) as raw,
                tarfile.open(fileobj=raw, mode="r|", bufsize=256 * 1024) as tar,
            ):
                for item, (name, size) in zip(tar, MEMBERS.items(), strict=True):
                    if item.name != name or item.size != size or not item.isfile():
                        raise ValueError("Unexpected archive member")
                    with tar.extractfile(item) as member:
                        if records is None:
                            records, people, names, facts = _assignments(member)
                        else:
                            facts["history"] = _history(member, people, names)
    return records, facts


COHORTS = {
    "department": ((0,), "同部门"),
    "job": ((1,), "同岗位代码"),
    "family": ((0, 5), "同部门与职位族"),
    "title": ((4,), "同业务职称"),
    "both": ((0, 4), "同部门与业务职称"),
    "manager": ((3, 4), "同主管与业务职称"),
}
RULES = {"any": "至少一人持有", "majority": "超过一半持有", "all": "全员持有"}
MINIMUMS = (1, 5, 10, 20)


def _group(records, group):
    buckets = defaultdict(list)
    for row in records:
        key = tuple(row.attributes[i] for i in group)
        if all(x.strip() for x in key):
            buckets[key].append(row.held)
    return buckets


def _cohort_counts(people, rule):
    """Leave each person out of the vote, including on columns absent for this person."""
    n = len(people)
    threshold = {"any": 1, "majority": (n - 1) // 2 + 1, "all": n - 1}[rule]
    frequency = Counter(key for assignments in people for key in assignments)
    # An existing member contributes one vote to the full count: subtract it before comparing.
    possible = {key for key, count in frequency.items() if count >= threshold}
    robust = {key for key, count in frequency.items() if count > threshold}
    held = matched = added = extra_people = miss_people = exact = nonempty = exact_nonempty = 0
    for rights in people:
        kept = len(robust.intersection(rights))
        novel = len(possible) - len(possible.intersection(rights))
        dropped = len(rights) - kept
        held += len(rights)
        matched += kept
        added += novel
        extra_people += novel > 0
        miss_people += dropped > 0
        exact += not (novel or dropped)
        nonempty += bool(rights)
        exact_nonempty += bool(rights) and not (novel or dropped)
    return {
        "eligible": n,
        "held": held,
        "matched": matched,
        "added": added,
        "omitted": held - matched,
        "extra_people": extra_people,
        "miss_people": miss_people,
        "exact": exact,
        "nonempty": nonempty,
        "exact_nonempty": exact_nonempty,
    }


def _totals(groups, minimum):
    keys = (
        "eligible",
        "held",
        "matched",
        "added",
        "omitted",
        "extra_people",
        "miss_people",
        "exact",
        "nonempty",
        "exact_nonempty",
    )
    return {k: sum(g[k] for g in groups if g["eligible"] > minimum) for k in keys}


def compare(records, group: tuple[int, ...], minimum: int, rule: str) -> dict:
    if (
        not group
        or len(set(group)) != len(group)
        or type(minimum) is not int
        or minimum < 1
        or any(type(i) is not int or not 0 <= i < len(ATTRS) for i in group)
        or rule not in RULES
    ):
        raise ValueError("Choose known attributes, positive cohort size and a supported rule")
    buckets = _group(records, group)
    results = [_cohort_counts(people, rule) for people in buckets.values() if len(people) > minimum]
    return _totals(results, minimum)


def _permute(records, seed):
    """Shuffle assignment sets inside departments, preserving each individual's HR labels."""
    rng = random.Random(seed)
    phases = defaultdict(list)
    for person in records:
        phases[person.attributes[0]].append(person.held)
    for bucket in phases.values():
        rng.shuffle(bucket)
    return [Assignment(person.attributes, phases[person.attributes[0]].pop()) for person in records]


def study(path=ARCHIVE) -> dict:
    records, facts = load_public(path)
    grid = []
    for label, (group, _) in COHORTS.items():
        partition = _group(records, group)
        for rule in RULES:
            rows = [
                _cohort_counts(people, rule) for people in partition.values() if len(people) >= 2
            ]
            for size in MINIMUMS:
                summary = _totals(rows, size)
                grid.append({"group": label, "minimum": size, "rule": rule, **summary})
    controls = []
    for seed in range(1213, 1223):
        row = compare(_permute(records, seed), COHORTS["both"][0], 5, "majority")
        controls.append({"seed": seed, **row})
    if facts["assigned"]["PERMGROUP"] != sum(len(a.held) for a in records):
        raise ValueError("Assignment population mismatch")
    return {
        "schema": "public-groups/1",
        "archive": SHA256,
        "facts": facts,
        "groups": {k: title for k, (_, title) in COHORTS.items()},
        "rules": RULES,
        "minimums": list(MINIMUMS),
        "grid": grid,
        "controls": controls,
    }
