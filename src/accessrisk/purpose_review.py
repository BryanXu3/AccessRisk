"""Choose the next evidence to request for one synthetic, one-day support ticket.

Rights, role selections and possible tasks are three distinct bit sets. A zero
role selection is a valid decision. None means no such decision can be justified.
"""

from __future__ import annotations

import re
from functools import cache, reduce
from itertools import combinations, product
from operator import and_, or_

from .enterprise_fixture import AS_OF, PERMITTED_FIELDS, day
from .enterprise_iam import digest, expand_roles
from .governance import dataset

SCHEMA = "purpose-review/1"
PERSON = "E101"
BOARD = "order_summary"
Q, C, P, X, Y = 1, 2, 4, 8, 16

# Order determines the bit positions in the offline evidence table.
ACTIONS = (
    ("order_lookup", 6, "oms", "view", "masked"),
    ("contact_masked", 4, "crm", "view", "masked"),
    ("phone_plain", 2, "crm", "view", "plain"),
    ("order_export", 4, "oms", "export", "plain"),
    ("contact_export", 4, "crm", "export", "plain"),
)
ROLES = ("orders", "contacts", "service", "callback", "customer_ops", "order_admin")
QUESTIONS = (
    ("任务单", "是否需要逐笔核对订单？"),
    ("验收单", "是否必须逐人核实客户档案？"),
    ("渠道清单", "是否涉及回拨或下载交付？"),
    ("回拨派单", "是否需要本人打电话？"),
    ("文件交接单", "是否需要下载明细？"),
    ("数据负责人", "是否允许查看脱敏客户档案？"),
)
# These mutually exclusive future duties are independent of the employee's existing duty.
TASKS = (
    ("board", "只看汇总", 0, 0, "000000"),
    ("order", "核对订单", Q, Q, "100000"),
    ("assist", "查单可辅查客户", Q, Q | C, "100001"),
    ("identity", "核对订单与客户", Q | C, Q | C, "110001"),
    ("profile", "核对客户", C, C, "010001"),
    ("call", "客户回拨", C | P, C | P, "011101"),
    ("send", "交付客户明细", C | Y, C | Y, "011011"),
    ("ship", "交付订单明细", Q | X, Q | X, "101010"),
)
MODES = ("current", "split")


class StalePurpose(ValueError):
    """The client and server have different evidence or results."""


def _require(ok: bool) -> None:
    if not ok:
        raise RuntimeError("The synthetic ticket, role projections or evidence no longer match.")


def _inputs(company: dict) -> tuple[list[dict], list[dict]]:
    """Verify the assumptions under which whole operations can stand for atomic rights."""
    _require(company["as_of"] == AS_OF.isoformat() == "2026-12-13")
    catalog, roles = company["actions"], company["roles"]
    _require(roles == expand_roles(roles, catalog))
    definitions = (*ACTIONS, (BOARD, 3, "bi", "view", "aggregate"))
    actions = []
    for i, (code, width, system, operation, exposure) in enumerate(definitions):
        act = catalog[code]
        asset, names = PERMITTED_FIELDS[code].split(":")
        expected = {f"{asset}.{field}" for field in names.split()}
        _require(
            (act["id"], act["asset"], act["system"], act["operation"], act["exposure"])
            == (code, asset, system, operation, exposure)
            and act["complete"] is True
            and act["external"] is (operation == "export")
            and not act["issues"]
            and not company["protection"][code]
            and len(act["fields"]) == len(expected) == width
            and set(act["fields"]) == expected
        )
        if code != BOARD:
            actions.append({"id": code, "bit": 1 << i, "w": width, "title": act["title"]})

    person = company["people"][PERSON]
    _require(
        (person["id"], person["region"], person["status"], person["job"], person["department"])
        == (PERSON, "east", "active", "订单客服", "客户服务部")
        and len(person["grants"]) == len(person["effective"]) == len(person["audit"]) == 1
        and roles["board"]["effective"] == [BOARD]
    )
    grant, held, event = person["grants"][0], person["effective"][0], person["audit"][0]
    _require(
        grant["role"] == "board"
        and grant["id"] == f"{PERSON}-G1"
        and grant["active"] is True
        and grant["scope"] == "home"
        and grant["areas"] == ["east"]
        and type(grant["start"]) is int
        and type(grant["end"]) is int
        and grant["start"] <= -1 < 0 < grant["end"]
        and (grant["since"], grant["until"]) == (day(grant["start"]), day(grant["end"]))
        and held["sources"]
        == [
            {
                "grant": grant["id"],
                "path": grant["path"],
                "via": ["board"],
                "start": grant["start"],
                "end": grant["end"],
            }
        ]
        and held["action"] == event["action"] == BOARD
        and held["fields"] == event["fields"] == catalog[BOARD]["fields"]
        and held["region"] == event["region"] == "east"
        and held["last_success"] == event["date"] == day(-1)
        and type(event["age"]) is int
        and event["age"] == 1
        and event["result"] == "success"
        and event["system"] == "bi"
    )
    # Ignore roles that repeat the board, are unresolved, or violate every task's ceiling.
    bits = {act["id"]: act["bit"] for act in actions}
    candidates = {}
    for code, role in roles.items():
        extra = set(role["effective"]) - {BOARD}
        if role["complete"] and extra and extra <= bits.keys():
            candidates[code] = sum(bits[op] for op in extra)
    _require(candidates == dict(zip(ROLES, (Q, C, Q | C, C | P, C | Y, Q | X | P), strict=True)))
    _require(
        {key for key in ROLES if BOARD in roles[key]["effective"]} == {"service", "order_admin"}
    )
    choices = [
        {"id": code, "bit": 1 << i, "title": roles[code]["title"], "rights": candidates[code]}
        for i, code in enumerate(ROLES)
    ]
    choices.append(
        {"id": "export_only", "bit": 1 << len(ROLES), "title": "订单单独导出", "rights": X}
    )
    return actions, choices


def _plans(roles: list[dict]) -> list[int]:
    """Index by selected roles. Each action is charged once across all inheritance paths."""
    rights = [0]
    for role in roles:
        rights += [held | role["rights"] for held in rights]
    return rights


def _groups(tasks: list[dict], masks: set[int], actions: list[dict], roles: list[dict]) -> dict:
    plans = _plans(roles)
    widths = [sum(a["w"] for a in actions if a["bit"] & effective) for effective in plans]

    def rank(choice: int) -> tuple[int, int, int]:
        return widths[choice], choice.bit_count(), choice

    feasible = [
        {
            i
            for i, actual in enumerate(plans)
            if not task["required"] & ~actual and not actual & ~task["allowed"]
        }
        for task in tasks
    ]
    best = [min(s, key=rank, default=None) for s in feasible]
    result = {}
    for mask in sorted(masks):
        ids = [i for i in range(len(tasks)) if mask & (1 << i)]
        blocked = sum(1 << i for i in ids if best[i] is None)
        common = set.intersection(*(feasible[i] for i in ids)) if ids else set()
        safe = min(common, key=rank, default=None)
        least = safe if safe is not None and all(best[i] == safe for i in ids) else None
        if not ids:
            kind = "conflict"
        elif blocked == mask:
            kind = "redesign"
        elif least is not None:
            kind = "ready"
        else:
            kind = "ask"
        result[str(mask)] = {
            "lower": reduce(or_, (tasks[i]["required"] for i in ids), 0),
            "upper": reduce(and_, (tasks[i]["allowed"] for i in ids)) if ids else 0,
            "blocked": blocked,
            "safe": safe,
            "least": least,
            "kind": kind,
        }
    return result


def _partition(tasks: list[dict]) -> tuple[dict[str, int], tuple[int, ...]]:
    """Only verified yes/no answers remove possibilities. Missing evidence removes a question."""
    size = len(QUESTIONS)
    _require(
        all(
            re.fullmatch(f"[01]{{{size}}}", task["signs"])
            and not task["required"] & ~task["allowed"]
            for task in tasks
        )
    )
    yes = tuple(
        sum(1 << i for i, task in enumerate(tasks) if task["signs"][j] == "1") for j in range(size)
    )
    states = {}
    for row in product("-u01", repeat=size):
        mask = (1 << len(tasks)) - 1
        for index, answer in enumerate(row):
            if answer == "1":
                mask &= yes[index]
            elif answer == "0":
                mask &= ~yes[index]
        states["".join(row)] = mask
    return states, yes


def _guidance(masks: dict[str, int], yes: tuple[int, ...], terminal: set[int]) -> dict:
    """Minimize the worst number of additional successful evidence checks."""

    @cache
    def adaptive(mask: int, pending: tuple[int, ...]) -> tuple[int | None, int | None]:
        if mask in terminal:
            return 0, None
        options = []
        for index in pending:
            no, ok = mask & ~yes[index], mask & yes[index]
            if not no or not ok:
                continue
            others = tuple(k for k in pending if k != index)
            left, right = adaptive(no, others)[0], adaptive(ok, others)[0]
            if left is not None and right is not None:
                options.append((1 + max(left, right), index))
        return min(options, default=(None, None))

    @cache
    def fixed(mask: int, pending: tuple[int, ...]) -> int | None:
        for size in range(len(pending) + 1):
            for selected in combinations(pending, size):
                cells = {mask}
                for index in selected:
                    cells = {
                        part
                        for group in cells
                        for part in (group & yes[index], group & ~yes[index])
                        if part
                    }
                if cells <= terminal:
                    return size
        return None

    table = {}
    for answers, mask in masks.items():
        if not mask:
            table[answers] = [0, None, None, None]
            continue
        pending = tuple(i for i, answer in enumerate(answers) if answer == "-")
        depth, question = adaptive(mask, pending)
        count = fixed(mask, pending)
        _require(
            (depth is None and count is None)
            or (depth is not None and count is not None and depth <= count)
        )
        table[answers] = [mask, depth, question, count]
    return table


def build_study(company: dict | None = None) -> dict:
    if company is None:
        company = dataset()[1]
    actions, roles = _inputs(company)
    tasks = [
        {"id": key, "title": title, "required": required, "allowed": allowed, "signs": signs}
        for key, title, required, allowed, signs in TASKS
    ]
    masks, yes = _partition(tasks)
    modes = {}
    stops = []
    for name in MODES:
        choices = roles if name == "split" else roles[:-1]
        groups = _groups(tasks, set(masks.values()), actions, choices)
        modes[name] = {"groups": groups}
        stops.append({int(m) for m, g in groups.items() if g["kind"] in ("ready", "redesign")})
    # One question table only works when both catalogs can stop for exactly the same sets.
    _require(stops[0] == stops[1])
    study = {
        "schema": SCHEMA,
        "synthetic": True,
        "as_of": company["as_of"],
        "person": PERSON,
        "kept": len(company["actions"][BOARD]["fields"]),
        "questions": [
            {"id": i, "title": title, "source": source}
            for i, (source, title) in enumerate(QUESTIONS)
        ],
        "actions": actions,
        "roles": roles,
        "tasks": tasks,
        "modes": modes,
        "states": _guidance(masks, yes, stops[0]),
    }
    study["fingerprint"] = digest({"company": digest(company), "study": study})
    return study


def check_purpose(company: dict, *, mode: str, answers: str, fingerprint: str) -> dict:
    """Never accept client-supplied conclusions, plans, identities or grant commands."""
    if (
        not isinstance(mode, str)
        or mode not in MODES
        or not isinstance(answers, str)
        or not re.fullmatch(r"[-u01]{6}", answers)
        or not isinstance(fingerprint, str)
        or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
    ):
        raise ValueError("Choose a ticket catalog, six evidence states and a snapshot fingerprint.")
    study = build_study(company)
    if fingerprint != study["fingerprint"]:
        raise StalePurpose("The ticket study changed. Refresh the snapshot.")
    state = study["states"][answers]
    return {
        "schema": "purpose-check/1",
        "synthetic": True,
        "dry_run": True,
        "mode": mode,
        "answers": answers,
        "fingerprint": fingerprint,
        "state": state,
        "group": study["modes"][mode]["groups"][str(state[0])],
        "effects": [],
    }
