"""Verify the synthetic purpose study from field sets and distinguishable task pairs."""

import hashlib
import json
from functools import cache
from graphlib import TopologicalSorter
from itertools import combinations, product
from pathlib import Path

from accessrisk import enterprise_fixture as source

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "web/purpose-review-data.js"
GOVERNANCE = ROOT / "web/governance-data.js"
CATALOG = ROOT / "src/accessrisk/enterprise_catalog.json"
PROJECTIONS = ROOT / "src/accessrisk/operation_projections_v1.json"
ACTIONS = ("order_lookup", "contact_masked", "phone_plain", "order_export", "contact_export")
ROLES = ("orders", "contacts", "service", "callback", "customer_ops", "order_admin", "export_only")
TASKS = (
    ("board", "只看汇总", "", ""),
    ("order", "核对订单", "Q", "Q"),
    ("assist", "查单可辅查客户", "Q", "QC"),
    ("identity", "核对订单与客户", "QC", "QC"),
    ("profile", "核对客户", "C", "C"),
    ("call", "客户回拨", "CP", "CP"),
    ("send", "交付客户明细", "CY", "CY"),
    ("ship", "交付订单明细", "QX", "QX"),
)
# Each column records its own positive evidence, including optional customer access.
QUESTIONS = (
    ("任务单", "是否需要逐笔核对订单？", "order assist identity ship"),
    ("验收单", "是否必须逐人核实客户档案？", "identity profile call send"),
    ("渠道清单", "是否涉及回拨或下载交付？", "call send ship"),
    ("回拨派单", "是否需要本人打电话？", "call"),
    ("文件交接单", "是否需要下载明细？", "send ship"),
    ("数据负责人", "是否允许查看脱敏客户档案？", "assist identity profile call send"),
)
NAMES = tuple(row[0] for row in TASKS)
INDICES = tuple(range(len(QUESTIONS)))


def _json(value) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def digest(value) -> str:
    return hashlib.sha256(_json(value)).hexdigest()


def _check(actual, expected, context: str) -> None:
    if actual != expected:
        raise ValueError(f"{context} expected {expected!r}, got {actual!r}")


def company_snapshot() -> dict:
    raw = GOVERNANCE.read_bytes()
    prefix = b"window.GOVERNANCE = "
    if not raw.startswith(prefix) or not raw.endswith(b";\n"):
        raise ValueError("Unexpected governance snapshot wrapper")
    data = json.loads(raw[len(prefix) : -2])
    company = data["company"]
    _check(data["synthetic"] is True, True, "synthetic company")
    _check(digest(company), data["directory_revision"], "directory revision")
    _check(company["as_of"], source.AS_OF.isoformat(), "governance date")
    _check(company["as_of"], "2026-12-13", "study date")
    person = source.PEOPLE["E101"]
    record = company["people"]["E101"]
    for key, expected in {
        "name": "林澄",
        "job": "订单客服",
        "department": "客户服务部",
        "region": "east",
        "status": "active",
    }.items():
        _check(person[key], expected, f"E101.{key}")
        _check(record[key], expected, f"company.E101.{key}")
    _check(person["uses"], (("order_summary", 1),), "E101.uses")
    _check(len(person["grants"]), 1, "E101.grants")
    grant = person["grants"][0]
    _check((grant["role"], grant["path"], grant["scope"]), ("board", "华东看板组", "home"), "G1")
    _check(grant["start"] <= -1 and grant["end"] >= 1, True, "G1 coverage")
    (held,) = record["grants"]
    _check({k: held[k] for k in grant}, grant, "company.G1")
    _check((held["id"], held["active"], held["areas"]), ("E101-G1", True, ["east"]), "G1")
    (event,) = record["audit"]
    _check(
        (event["action"], event["age"], event["region"], event["result"]),
        ("order_summary", 1, "east", "success"),
        "E101.audit",
    )
    return company


def _catalog(company: dict) -> tuple[dict, dict]:
    catalog = json.loads(CATALOG.read_bytes())
    projections = json.loads(PROJECTIONS.read_bytes())
    assets = {r["id"]: r["fields"] for r in catalog["assets"]}
    actions = {r["id"]: r for r in catalog["actions"]}
    cells = {}
    for code, size in zip((*ACTIONS, "order_summary"), (6, 4, 2, 4, 4, 3), strict=True):
        action = actions[code]
        asset = action["asset"]
        fields = assets[asset] if action["columns"] == "*" else action["columns"]
        names = [f"{asset}.{field}" for field in fields if field in assets[asset]]
        _check((len(fields), len(set(names))), (size, size), code)
        approved, columns = source.PERMITTED_FIELDS[code].split(":")
        _check(sorted(names), sorted(f"{approved}.{f}" for f in columns.split()), code)
        _check(names, projections[code]["fields"], f"{code} projection")
        live = company["actions"][code]
        _check(
            (live["fields"], live["title"], live["complete"]), (names, action["title"], True), code
        )
        cells[code] = {(code, field, "east") for field in names}
    (entry,) = company["people"]["E101"]["effective"]
    for row in (entry, company["people"]["E101"]["audit"][0]):
        _check(
            {(row["action"], f, row["region"]) for f in row["fields"]},
            cells["order_summary"],
            "E101 kept fields",
        )

    inherits = {role: r["includes"] for role, r in source.ROLES.items()}
    closure = {}
    for role in TopologicalSorter(inherits).static_order():
        closure[role] = set(source.ROLES[role]["actions"]).union(
            *(closure[p] for p in inherits[role])
        )
    _check(closure["board"], {"order_summary"}, "board")
    additions = {k: v - closure["board"] for k, v in closure.items()}
    _check({k for k, v in additions.items() if v and v <= set(ACTIONS)}, set(ROLES[:-1]), "roles")
    for role in (*ROLES[:-1], "board"):
        actual = company["roles"][role]
        _check(
            (set(actual["effective"]), actual["title"], actual["complete"]),
            (closure[role], source.ROLES[role]["title"], True),
            role,
        )
    additions["export_only"] = {"order_export"}
    _check([_mask(additions[r], ACTIONS) for r in ROLES], [1, 2, 3, 6, 18, 13, 8], "net actions")
    return cells, additions


def _mask(items, order) -> int:
    return sum(1 << order.index(i) for i in set(items))


def _subsets(items):
    for n in range(len(items) + 1):
        yield from combinations(items, n)


def _groups(roles, cells, actions, reachable):
    """Intersect individual plan sets. Every cost uses unique action/field/region triples."""
    plans = {}
    for chosen in _subsets(roles):
        rights = set().union(*(cells[a] for role in chosen for a in actions[role]))
        plans[len(rights), len(chosen), _mask(chosen, ROLES)] = rights
    _check(len(plans), 2 ** len(roles), "role subsets")
    required, allowed, feasible, minima = {}, {}, {}, {}
    for name, _, need, cap in TASKS:
        required[name] = set().union(*(cells[ACTIONS["QCPXY".index(c)]] for c in need))
        allowed[name] = set().union(*(cells[ACTIONS["QCPXY".index(c)]] for c in cap))
        fit = {p for p, rights in plans.items() if required[name] <= rights <= allowed[name]}
        feasible[name] = fit
        best = min(fit, default=None)
        minima[name] = {p for p in fit if p[:2] == best[:2]}

    result = {}
    for group in reachable:
        blocked = {name for name in group if not feasible[name]}
        lower = set().union(*(required[name] for name in group))
        upper = set.intersection(*(allowed[name] for name in group)) if group else set()
        safe = set.intersection(*(feasible[name] for name in group)) if group else set()
        least = set.intersection(*(minima[name] for name in group)) if group else set()
        if not group:
            kind = "conflict"
        elif len(blocked) == len(group):
            kind = "redesign"
        else:
            kind = "ready" if least else "ask"
        result[str(_mask(group, NAMES))] = {
            "lower": _mask((a for a, _, _ in lower), ACTIONS),
            "upper": _mask((a for a, _, _ in upper), ACTIONS),
            "blocked": _mask(blocked, NAMES),
            "safe": min(safe)[2] if safe else None,
            "least": min(least)[2] if least else None,
            "kind": kind,
        }
    return result


def _distinctions(groups, signs):
    """The pair reduction is valid only if a leaf is exactly a single outcome class."""
    labels = {name: groups[str(1 << i)]["least"] for i, name in enumerate(NAMES)}
    for key, group in groups.items():
        members = {labels[n] for i, n in enumerate(NAMES) if int(key) & (1 << i)}
        _check(group["kind"] in {"ready", "redesign"}, len(members) == 1, f"leaf {key}")
    _check(len(set(labels.values())), 7, "distinct outcomes")
    return {
        (a, b): frozenset(q for q in INDICES if signs[a][q] != signs[b][q])
        for a, b in combinations(NAMES, 2)
        if labels[a] != labels[b]
    }


def _states(matches: dict, signs: dict, cuts: dict) -> dict:
    """A fixed questionnaire must hit every pair. Test adaptive budgets in ascending order."""

    @cache
    def root(pairs, available, budget):
        if budget:
            for q in available:
                if not any(q in cuts[p] for p in pairs):
                    continue
                rest = tuple(i for i in available if i != q)
                for value in "01":
                    child = frozenset(
                        (a, b) for a, b in pairs if signs[a][q] == signs[b][q] == value
                    )
                    if child and root(child, rest, budget - 1) is None:
                        break
                else:
                    return q
        return None

    @cache
    def costs(pairs, available):
        if not pairs:
            return 0, None, 0
        fixed = next(
            (len(s) for s in _subsets(available) if all(not cuts[p].isdisjoint(s) for p in pairs)),
            None,
        )
        if fixed is None:
            return None, None, None
        for budget in range(1, fixed + 1):
            q = root(pairs, available, budget)
            if q is not None:
                return budget, q, fixed
        raise ValueError("Fixed questionnaire should provide an adaptive upper bound")

    states = {}
    for code, group in matches.items():
        pairs = frozenset(p for p in combinations(group, 2) if p in cuts)
        available = tuple(q for q in INDICES if code[q] == "-")
        values = costs(pairs, available) if group else (None, None, None)
        states[code] = [_mask(group, NAMES), *values]
    return states


def _certificate(states, cuts, signs):
    # Seven distinct outcomes cannot fit in four binary leaves. Replay a three-level tree.
    tree = {"------": 0, "0-----": 2, "0-0---": 1, "0-1---": 3, "1-----": 1, "10----": 2}
    leaves = set()
    for answers in signs.values():
        code = "------"
        while code in tree:
            q = tree[code]
            _check(states[code][2], q, f"adaptive branch {code}")
            code = code[:q] + answers[q] + code[q + 1 :]
        _check(states[code][1:], [0, None, 0], f"leaf {code}")
        leaves.add(code)
    _check((len(leaves), max(6 - c.count("-") for c in leaves)), (7, 3), "adaptive tree")
    # Questions 0 and 1 are forced. The remaining triangle needs at least two vertices.
    for pair, required in {
        ("board", "order"): {0},
        ("assist", "identity"): {1},
        ("profile", "call"): {2, 3},
        ("profile", "send"): {2, 4},
        ("call", "send"): {3, 4},
    }.items():
        _check(cuts.get(pair), required, f"fixed lower bound {pair}")
    winners = [s for s in combinations(INDICES, 4) if all(set(s) & d for d in cuts.values())]
    _check(winners, [(0, 1, 2, 3), (0, 1, 2, 4), (0, 1, 3, 4)], "fixed witnesses")
    _check(states["------"], [255, 3, 0, 4], "initial state")


def compute() -> dict:
    company = company_snapshot()
    cells, additions = _catalog(company)
    signs = {n: "".join("1" if n in yes.split() else "0" for _, _, yes in QUESTIONS) for n in NAMES}
    matches = {
        "".join(code): tuple(
            n
            for n in NAMES
            if all(answer in "-u" or signs[n][q] == answer for q, answer in enumerate(code))
        )
        for code in product("-u01", repeat=len(QUESTIONS))
    }
    reachable = set(matches.values())
    _check((len(matches), len(reachable)), (4096, 41), "coverage")
    modes = {}
    for mode, roles in (("current", ROLES[:-1]), ("split", ROLES)):
        groups = _groups(roles, cells, additions, reachable)
        modes[mode] = {"groups": groups}
        cuts = _distinctions(groups, signs)
        candidate = _states(matches, signs, cuts)
        _certificate(candidate, cuts, signs)
        if mode == "current":
            states = candidate
        elif candidate != states:
            raise ValueError("The two catalogs need different question policies")

    study = {
        "schema": "purpose-review/1",
        "synthetic": True,
        "person": "E101",
        "as_of": company["as_of"],
        "kept": len(cells["order_summary"]),
        "questions": [{"id": i, "title": t, "source": s} for i, (s, t, _) in enumerate(QUESTIONS)],
        "actions": [
            {"id": a, "bit": 1 << i, "title": company["actions"][a]["title"], "w": len(cells[a])}
            for i, a in enumerate(ACTIONS)
        ],
        "roles": [
            {
                "id": r,
                "bit": 1 << i,
                "rights": _mask(additions[r], ACTIONS),
                "title": company["roles"][r]["title"] if r != "export_only" else "订单单独导出",
            }
            for i, r in enumerate(ROLES)
        ],
        "tasks": [
            {
                "id": n,
                "title": t,
                "signs": signs[n],
                "required": _mask(need, "QCPXY"),
                "allowed": _mask(cap, "QCPXY"),
            }
            for n, t, need, cap in TASKS
        ],
        "states": states,
        "modes": modes,
    }
    study["fingerprint"] = digest({"company": digest(company), "study": study})
    return study


def verify(expected: dict, source_bytes: bytes) -> None:
    """Exact bytes reject duplicate keys, bool/int aliases, and additional JavaScript."""
    wire = b"window.PURPOSE_REVIEW=" + _json(expected) + b";\n"
    if wire != source_bytes:
        offset = next(
            (i for i, (a, b) in enumerate(zip(wire, source_bytes)) if a != b),
            min(len(wire), len(source_bytes)),
        )
        raise ValueError(f"Purpose snapshot differs from the independent result at byte {offset}")


def main() -> None:
    verify(compute(), REPORT.read_bytes())
    print("两目录均已核验，共枚举 64 + 128 个角色子集，每个目录覆盖 41 个集合及 4096 种答题码。")
    print("7 种终局需要至少 3 层二元问答，逐任务回放 3 层树已通过。")
    print("固定问卷必选 0、1，且 2、3、4 至少选两题。全部最优组合为 0123、0124、0134。")


if __name__ == "__main__":
    main()
