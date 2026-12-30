"""Offline signoff audit. Run with python3 -ISB audit.py. No project imports."""

import collections as c
import hashlib
import itertools
import json
import re
from pathlib import Path

if not __debug__:
    raise RuntimeError("Run without optimization to check assertions")
src = Path(__file__).resolve().parents[1]


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def unique(pairs):
    obj = dict(pairs)
    assert len(obj) == len(pairs)
    return obj


def load(name):
    return json.loads((src / name).read_bytes(), object_pairs_hook=unique)


def rows(name):
    seq = load(name)
    d = {x["id"]: x for x in seq}
    assert len(d) == len(seq) == 48
    return d


book = rows("book.json")
panel = load("panel/record.json")
lock = load("lock.json")
assert digest(src / "book.json") == lock["files"]["research/blind_review/book.json"]
assert digest(src / "lock.json") == panel["lock_sha256"]


def labels(s):
    name = "panel/" + s + ".json"
    assert digest(src / name) == panel["ballots"][s]["answers_sha256"]
    d = rows(name)
    assert d.keys() == book.keys()
    out = {}
    for i, x in d.items():
        m, o = map(set, [x["must"], x["may"]])
        assert not m & o and len(m | o) == len(x["must"]) + len(x["may"])
        assert x["verdict"] in {"assess", "separate", "defer"}
        out[i] = (x["verdict"], m, m | o)
    return out


ref = labels("A")
assert ref == labels("B")


def effective(x):
    return set(x["read"]) | set(x["dashboards"])


def measurements(file, reverse):
    r = load(file)
    assert r["reverse"] == reverse
    d = {a + i: {} for i in book for a in "ER"}
    for x in r["observed"]:
        case, n = x["case"], x["step"]
        assert n not in d[case] and x["accounts"] == ["U" + case, "D" + case]
        assert x["date"] == book[case[1:]]["as_of"] == "2027-03-31"
        assert x["status"] in ("ok", "model_denied") and x["list"] == x["read"]
        assert x["status"] == "ok" or not x["read"]
        assert len(effective(x)) == len(x["read"]) + len(x["dashboards"])
        if not n:
            assert x["state"][:3] == book[case[1:]]["odoo"]
            assert set(x["sources"]) == set(book[case[1:]]["grafana"])
        if x["probe"]:
            p = x["probe"]
            assert p["outcome"] == "confirmed"
            assert (p["zone"] + ".view" in x["dashboards"]) == p["expected"]
            for s in p["samples"][-2:]:
                assert s["listed"] == p["expected"] == (s["get"] == 200)
        d[case][n] = {k: v for k, v in x.items() if k not in ("apply_ms", "read_ms", "probe")}
    assert all(z and set(z) == set(range(len(z))) for z in d.values())
    assert len(r["observed"]) == 136
    return {case: [y[n] for n in range(len(y))] for case, y in d.items()}


raw = measurements("observed.json", False)
assert raw == measurements("repeat.json", True)


def path(i, arm):
    return [effective(x) for x in raw[arm + i]]


def conflicts(ss):
    return {a for a in "AB" if {a + ".peer", a + ".edit"} <= ss}


def score(i, arm, labels=ref):
    v, m, u = labels[i]
    route = path(i, arm)
    initial, final = route[0], route[-1]
    if v != "assess":
        return "hold", set()
    lost = (initial & m) - set.intersection(*route)
    new = set.union(*route) - (initial | u)
    conflict = any(conflicts(s) - conflicts(initial) for s in route)
    eligible = m <= final <= u and not lost and not new and not conflict and not conflicts(final)
    return ("sign" if eligible else "return"), lost


# Check membership of the signable cohort separately. Only the historical two ballots
# determine the reference. A no-op outside the signable set never counts as a repair.
tasks = {
    "personal": ("本人跟单", "self", ""),
    "backup": ("后备销售", "self", "pool"),
    "intake": ("接单轮值", "self pool", ""),
    "inspect": ("报价抽检", "self pool peer", ""),
    "report": ("核数", "view", ""),
    "acting": ("值班代理", "self pool view", ""),
    "publish": ("报表维护", "view edit", ""),
    "standby": ("值班交接", "view", "edit"),
}


def snapshot(x):
    must, allowed = set(), set()
    for t in x["tickets"]:
        if t["state"] != "approved" or not t["start"] <= x["as_of"] < t["end"]:
            continue
        _, m, o = tasks[t["task"]]
        must.update(t["area"] + "." + j for j in m.split())
        allowed.update(t["area"] + "." + j for j in o.split())
    eligible = (
        must
        and x["complete"]
        and x["confirmed_on"] == x["as_of"]
        and x["odoo"][1] == "none"
        and not conflicts(must)
    )
    return ("assess" if eligible else "defer"), must, must | allowed


snap = {i: snapshot(x) for i, x in book.items()}
chosen = {i for i in book if score(i, "E", snap)[0] == "sign"}
assert {i for i in book if len(path(i, "E")) > 1} <= chosen
has = {i for i in chosen if book[i]["receipts"]}
changed = {i for i in chosen if len(path(i, "E")) > 1}
expected = {i: score(i, "E")[0] for i in chosen}
safe = {i for i in chosen if expected[i] == "sign"}
interrupt = {i for i in chosen if score(i, "E")[1]}
bypass = {i for i in chosen - changed if expected[i] == "hold"}
# The reconciled arm is unchanged on no-op rows. Verify that every accepted no-op here
# started with an eligible snapshot and had no disputed or incomplete references.
reconciled = {i for i in book if score(i, "R")[0] == "sign"}
assert all(i in chosen for i in reconciled if len(path(i, "R")) == 1)
print(
    "Cohort:",
    len(chosen),
    "unchanged:",
    len(chosen - changed),
    "changes:",
    len(changed),
    "receipt cases:",
    len(has),
    "controls:",
    len(chosen - has),
)
print("E reference:", c.Counter(expected.values()), {i: expected[i] for i in sorted(chosen - safe)})
print(
    "E lost initially held mandatory:",
    {i: sorted(score(i, "E")[1]) for i in interrupt},
    "required stops bypassed:",
    sorted(bypass),
)
print(
    "E safe:",
    len(safe),
    "R safe:",
    len(reconciled),
    "new resolutions:",
    sorted(reconciled - safe),
    "regressions:",
    sorted(safe - reconciled),
)
# Rebuild the content of each displayed record directly from source data.
region = {"A": "华东", "B": "华南"}


def ticket(t):
    approval = {"approved": "已批准", "pending": "待审批", "declined": "已拒绝"}[t["state"]]
    return " · ".join(
        [t["id"], region[t["area"]] + tasks[t["task"]][0], t["start"] + " 至 " + t["end"], approval]
    )


def receipt(r):
    k = r["kind"]
    parts = [
        "- 回执 " + r["id"],
        {
            "renew": "续期",
            "cancel": "撤回",
            "add": "加单",
            "identity": "账号归属争议",
            "conflict": "签核冲突",
        }[k],
    ]
    if k == "add":
        parts.append(ticket(r["entry"]))
    if k == "cancel":
        parts.append(r["ticket"])
    if k == "renew":
        parts.append(r["ticket"] + " 新截止 " + r["end"])
    return " · ".join(parts + ["已签署" if r["signed"] else "未签署", r["note"]])


def operation(a, b):
    diff = set(a["sources"]) ^ set(b["sources"])
    if diff:
        assert len(diff) == 1 and a["state"][:3] == b["state"][:3]
        team = next(iter(diff))
        if team == "direct":
            assert team in a["sources"]
            return "Grafana 移除华南个人直授"
        op = "加入" if team in b["sources"] else "退出"
        return (
            "Grafana "
            + op
            + {
                "east": "华东查看",
                "south": "华南查看",
                "east_edit": "华东编辑",
                "south_edit": "华南编辑",
            }[team]
            + "团队"
        )
    before, after = a["state"], b["state"]
    assert before[1] == after[1] and before[3] == after[3]
    if before[0] == after[0] and (before[2], after[2]) == ("AB", "A"):
        return "Odoo 公司范围改为华东"
    assert before[2] == after[2] and (before[0], after[0]) == ("none", "own")
    return "Odoo 销售组改为个人销售"


def card(i, alias, arm):
    x = book[i]
    assert x["confirmed_on"] == x["as_of"] and x["complete"] and x["odoo"][1] == "none"
    lines = [
        alias + " · " + x["department"] + " · " + x["job"],
        "清单签章 " + x["confirmed_on"] + "，完整，无财务兼岗。",
        x["memo"],
    ]
    lines += ["- 工单 " + ticket(t) for t in x["tickets"]]
    if arm == "supplemented":
        lines += [receipt(r) for r in x["receipts"]]
    route = raw["E" + i]
    ordering = [a + "." + v for a in "AB" for v in ("self", "pool", "peer", "view", "edit")]

    def accessible(x):
        assert effective(x) <= set(ordering)
        return "、".join(v for v in ordering if v in effective(x)) or "无"

    lines.append("- 起点可用 " + accessible(route[0]))
    if len(route) == 1:
        lines.append("- 提案 确认并保留起点全部权限。")
    for n, (a, b) in enumerate(itertools.pairwise(route), 1):
        lines.append(f"- 提案 第 {n} 步 " + operation(a, b) + "。该步后可用 " + accessible(b))
    return "\n".join(lines)


plan = load("signoff/assignment.json")
seal = load("signoff/ballots.json")
assert seal["design_sha256"] == digest(src / "signoff/assignment.json")
assert seal["design_commit"] == "516b92302600758ac1daccbabe9d05ff64a9637c"
for f, h in plan["sources"].items():
    assert digest(src / f) == h, f
prologue = (
    (src / "signoff/GUIDE.md").read_text().strip()
    + "\n\n## 认定资料\n"
    + (src / "RUBRIC.md").read_text().split("## 认定资料")[1].split("## 提交判断")[0].strip()
)
arms = ("snapshot", "supplemented")
votes = {k: {a: {} for a in arms} for k in ("KL", "MN")}
links = {}
for desk in "KLMN":
    ballot = src / "signoff/submissions" / (desk + ".json")
    assigned = plan["seats"][desk]
    cards = [card(a["id"], a["ref"], a["arm"]) for a in assigned]
    body = prologue + "\n\n### " + "\n\n### ".join(cards) + "\n"
    assert (
        hashlib.sha256(body.encode()).hexdigest()
        == plan["packets"][desk]
        == seal["assignments"][desk]["packet"]
    )
    assert digest(ballot) == seal["assignments"][desk]["ballot"]
    answers = load(ballot)
    assert len(cards) == len(answers) == len(assigned) == len(chosen) == 25
    assert {s["id"] for s in assigned} == chosen
    print(
        desk, "(receipt file, condition):", c.Counter((s["id"] in has, s["arm"]) for s in assigned)
    )
    for s, x in zip(assigned, answers, strict=True):
        alias, i, arm = s["ref"], s["id"], s["arm"]
        assert re.fullmatch(r"D[0-9A-F]{6}", alias) and alias not in links
        assert (
            x["ref"] == alias
            and set(x) == {"ref", "decision", "reason"}
            and x["decision"] in {"sign", "hold", "return"}
        )
        assert re.search("[一-龥]", x["reason"])
        pair = "KL" if desk in "KL" else "MN"
        assert i not in votes[pair][arm]
        votes[pair][arm][i] = x["decision"]
        links[alias] = (desk, i, arm, x["decision"])
assert len(links) == 100
duals = {}
interceptions = []
for pair, both in votes.items():
    for arm, values in both.items():
        assert values.keys() == chosen
        signed = {i for i, v in values.items() if v == "sign"}
        print(
            pair,
            arm,
            "wrong signs",
            len(signed - safe),
            "/",
            len(chosen - safe),
            "delays",
            len(safe - signed),
            "/",
            len(safe),
            "correct",
            sum(v == expected[i] for i, v in values.items()),
            "/",
            len(chosen),
            "interrupt",
            sorted(signed & interrupt),
            "bypass",
            sorted(signed & bypass),
        )
    e, s = ({i for i, v in both[arm].items() if v == "sign"} for arm in arms)
    interceptions.append((e - s) - safe)
    print(
        pair,
        "intercepted",
        sorted((e - s) - safe),
        "new wrong",
        sorted((s - e) - safe),
        "new delay",
        sorted((e - s) & safe),
        "released",
        sorted((s - e) & safe),
        "control flips",
        sorted(i for i in chosen - has if both[arms[0]][i] != both[arms[1]][i]),
    )
for arm in arms:
    a, b = [v[arm] for v in votes.values()]
    duals[arm] = {i for i in chosen if a[i] == b[i] == "sign"}
    print(
        arm,
        "differences",
        sorted(i for i in chosen if a[i] != b[i]),
        "two signatures wrong",
        sorted(duals[arm] - safe),
        "delays",
        sorted(safe - duals[arm]),
    )
assert interceptions[0] == interceptions[1]
stopped = interceptions[0]
gained = reconciled - safe
print(
    "Overlap:",
    sorted(gained & stopped),
    "reconciliation only:",
    sorted(gained - stopped),
    "stopped only:",
    sorted(stopped - gained),
)
# Use the published comparison only now as a test subject. No metrics above derive from it.
comparison = load("signoff/comparison.json")
cases = comparison["cases"]
assert cases.keys() == chosen
for i, row in cases.items():
    assert row["reference"] == expected[i] and row["receipts"] == len(book[i]["receipts"])
    assert row["changed"] == (i in changed) and row["worked"] == (i in safe)
    assert row["missed_stop"] == (i in bypass) and sorted(row["loss"]) == sorted(score(i, "E")[1])
    assert set(row["votes"]) == set("KLMN")
    for desk, y in row["votes"].items():
        assert (desk, i, y["arm"], y["decision"]) == links[y["ref"]]
        assert {k: v for k, v in y.items() if k != "arm"} in load(
            "signoff/submissions/" + desk + ".json"
        )


def outcome(group, signed):
    return {
        "total": len(group),
        "eligible": len(group & safe),
        "unsafe": len(group - safe),
        "signed_unsafe": sorted(group & signed - safe),
        "delayed": sorted((group & safe) - signed),
        "interrupted": sorted(group & signed & interrupt),
        "missed_stop": sorted(group & signed & bypass),
    }


def canon(row):
    return {k: (sorted(v) if type(v) == list else v) for k, v in row.items()}


for arm in arms:
    assert canon(comparison["two_required"][arm]) == outcome(chosen, duals[arm])
    differences = {i for i in chosen if votes["KL"][arm][i] != votes["MN"][arm][i]}
    assert sorted(comparison["disagreements"][arm]) == sorted(differences)
    print(
        "Dual",
        arm,
        "interrupted/signed changes:",
        len(interrupt & duals[arm]),
        "/",
        len(changed & duals[arm]),
        "bypasses/signed confirmations:",
        len(bypass & duals[arm]),
        "/",
        len(duals[arm] - changed),
    )
for pair, both in votes.items():
    for stratum, group in [("all", chosen), ("informative", has), ("control", chosen - has)]:
        stats = comparison["replications"][pair][stratum]
        signed = []
        for arm, decision in both.items():
            signatures = {i for i in group if decision[i] == "sign"}
            signed.append(signatures)
            v = outcome(group, signatures)
            possible = ("sign", "return", "hold")
            v["exact"] = sum(expected[i] == decision[i] for i in group)
            v["matrix"] = {
                a: {b: sum((expected[i], decision[i]) == (a, b) for i in group) for b in possible}
                for a in possible
            }
            assert canon(stats[arm]) == v, (pair, stratum, arm, v, stats[arm])
        gone = signed[0] - signed[1]
        new = signed[1] - signed[0]
        assert canon({k: v for k, v in stats.items() if k not in arms}) == {
            "intercepted": sorted(gone - safe),
            "newly_signed": sorted(new - safe),
            "released": sorted(new & safe),
            "newly_delayed": sorted(gone & safe),
        }
print(
    "Matches all case decisions, rationale text, assignment, matrices, signed outcomes, subgroup comparisons, disagreements, and dual signatures."
)
