"""Deterministic synthetic exports. No free text, identities or business row contents."""

from __future__ import annotations

import csv
import json
from contextlib import ExitStack
from pathlib import Path
from random import Random

from .enterprise_fixture import DUTIES, REGIONS

SEED = 20261213
SIZE = 5000
VERSION = "synthetic-roster/1"
DEPARTMENTS = {
    "service": "客户服务部",
    "operations": "客户运营部",
    "finance": "资金结算部",
    "analytics": "经营分析部",
    "risk": "内部审计部",
}
JOBS = {
    "agent": "订单客服",
    "desk": "工单联查",
    "analyst": "区域分析",
    "pay": "支付经办",
    "review": "独立复核",
    "reconcile": "资金对账",
    "standby": "年结备岗",
    "inspect": "跨区抽检",
    "call": "客户回拨",
    "campaign": "联络清单交付",
}
# Staffing mix, distinct from actual assignment templates and the duty owner's policy.
POSTS = {
    "agent": ("service", "track", 23),
    "desk": ("service", "identity", 18),
    "analyst": ("analytics", "summary", 14),
    "pay": ("finance", "submit", 10),
    "review": ("finance", "verify", 9),
    "reconcile": ("finance", "settle", 13),
    "standby": ("finance", "close", 7),
    "inspect": ("risk", "nation", 6),
    "call": ("operations", "recall", 0),
    "campaign": ("operations", "outbound", 0),
}
TEMPLATES = {
    "agent": ("orders",),
    "desk": ("service",),
    "analyst": ("board",),
    "pay": ("maker",),
    "review": ("checker",),
    "reconcile": ("settle",),
    "standby": ("checker",),
    "inspect": ("audit",),
    "call": ("callback",),
    "campaign": ("customer_ops",),
}
# Observed operations are sampled from role-specific workloads, independent of task labels.
WORK = {
    "orders": ("order_lookup",),
    "contacts": ("contact_masked",),
    "board": ("order_summary",),
    "service": ("order_lookup", "contact_masked", "order_summary"),
    "order_admin": ("order_lookup", "order_export", "phone_plain", "order_summary"),
    "callback": ("phone_plain", "contact_masked"),
    "customer_ops": ("contact_export", "contact_masked"),
    "settle": ("cash_reconcile",),
    "maker": ("pay_submit", "cash_reconcile"),
    "checker": ("pay_approve", "cash_reconcile"),
    "audit": ("audit_view",),
    "legacy": ("legacy_export",),
}
TABLES = {
    "people": "status",
    "posts": "dept job region duty kind start end",
    "grants": "source via role scope start end",
    "logins": "system age",
    "events": "action region age result",
    "coverage": "system days login_days",
}
NUMBERS = {"source", "start", "end", "age", "days", "login_days"}


def _employee(rng, subject, systems, login_rng):
    def coin(p):
        return rng.random() < p

    def area(exclude=None):
        return rng.choice([a for a in REGIONS if a != exclude])

    def post(job, region, kind, start, end):
        dept, task, _ = POSTS[job]
        return {
            "dept": dept,
            "job": job,
            "region": region,
            "duty": task,
            "kind": kind,
            "start": start,
            "end": end,
        }

    status = rng.choices(["active", "moved", "left"], [82, 12, 6])[0]
    job = rng.choices(list(POSTS), [p[2] for p in POSTS.values()])[0]
    home = area()
    tenure = rng.randint(390, 650) if job == "standby" else rng.randint(80, 500)
    start = -rng.randint(2, 60) if status == "moved" else -tenure
    end = -rng.randint(1, 35) if status == "left" else DUTIES[POSTS[job][1]]["days"]
    posts = [post(job, home, "primary", start, end)]
    if status == "moved":
        old = rng.choice(["agent", "desk", "analyst", "pay", "reconcile"])
        posts.append(
            post(old, area(home) if old == job or coin(0.65) else home, "previous", -tenure, start)
        )
    if status != "left" and coin(0.24):
        new = rng.choice(["call", "campaign", "agent", "analyst", "reconcile", "review"])
        other = area(home) if new == job or coin(0.66) else home
        term = min(end, DUTIES[POSTS[new][1]]["days"], rng.randint(1, 6))
        since = 0 if new in {"call", "campaign"} else max(start, -rng.randint(1, 6))
        posts.append(post(new, other, "relief", since, term))

    grants = []

    def grant(role, scope, begin, until, via=None):
        via = via or ("group" if coin(0.55) else "direct")
        grants.append(
            {
                "source": len(grants) + 1,
                "via": via,
                "role": role,
                "scope": scope,
                "start": begin,
                "end": until,
            }
        )

    for p in posts:
        roles = TEMPLATES[p["job"]]
        if p["job"] == "agent" and coin(0.64):
            roles = ("order_admin",)
        if p["job"] == "desk" and coin(0.37):
            roles = ("orders", "contacts")
        for role in roles:
            if coin(0.045):
                continue
            until = p["end"]
            if until <= 0 and coin(0.42):
                until = 60
            elif p["kind"] == "relief" and coin(0.34):
                until = 30
            elif until > 1 and coin(0.08):
                until = rng.randint(1, until - 1)
            scope = "all" if role == "audit" or coin(0.05) else p["region"]
            grant(role, scope, p["start"], until)
            if coin(0.14):
                via = "direct" if grants[-1]["via"] == "group" else "group"
                grant(role, scope, p["start"], until, via)
    if status != "left" and coin(0.11):
        grant(
            rng.choice(["legacy", "order_admin", "board", "customer_ops", "maker", "checker"]),
            home,
            start,
            45,
        )
    if status != "left" and job in {"pay", "review"} and coin(0.14):
        grant("maker" if job == "review" else "checker", home, start, 7)

    seen, events, coverage = {}, [], {}
    for g in grants:
        for i, action in enumerate(WORK[g["role"]]):
            system = systems[action]
            if system not in coverage:
                coverage[system] = min(tenure, 20 if coin(0.095) else 400)
            low = max(0, 1 - g["end"], 1 - end if status == "left" else 0)
            high = min(-g["start"], 399)
            if low > high:
                continue
            season = job == "standby" and system == "finance"
            if season and high >= 120:
                age = rng.randint(max(low, 120), min(high, 350))
            elif coin(0.77):
                age = rng.randint(low, min(high, low + 20))
            else:
                age = rng.randint(low, high)
            if coin(0.86):
                seen[system] = min(seen.get(system, 400), age)
            if age >= coverage[system] or not coin(0.72 if i == 0 else 0.32):
                continue
            region = area() if g["scope"] == "all" else g["scope"]
            result = "denied" if coin(0.15) else "success"
            events.append({"action": action, "region": region, "age": age, "result": result})

    # Independent login-feed retention and one success per distinct observed system day.
    windows = {s: min(tenure, 14 if login_rng.random() < 0.08 else 400) for s in coverage}
    logins = []
    for system, last in seen.items():
        if last >= windows[system]:
            continue
        logins.append({"system": system, "age": last})
        for age in range(last + 1, min(30, windows[system])):
            if login_rng.random() < 0.55 and any(
                g["start"] <= -age < g["end"] and any(systems[a] == system for a in WORK[g["role"]])
                for g in grants
            ):
                logins.append({"system": system, "age": age})

    return {
        "id": subject,
        "status": status,
        "posts": posts,
        "grants": grants,
        "logins": logins,
        "events": events,
        "coverage": [
            {"system": s, "days": n, "login_days": windows[s]} for s, n in coverage.items()
        ],
    }


def _validate(size, seed):
    if (
        type(size) is not int
        or not 1 <= size <= 20000
        or type(seed) is not int
        or not 0 <= seed < 2**32
    ):
        raise ValueError("Choose 1–20000 synthetic employees and a 32-bit unsigned seed")


def _synthetic(size, seed):
    projections = json.loads(Path(__file__).with_name("operation_projections_v1.json").read_text())
    systems = {k: v["system"] for k, v in projections.items()}
    rng = Random(seed)
    login_rng = Random(seed ^ 0xA17C)
    for i in range(1, size + 1):
        yield _employee(rng, f"S{i:05d}", systems, login_rng)


def _lines(size, seed):
    yield "manifest", ["version", "size", "seed"]
    yield "manifest", [VERSION, str(size), str(seed)]
    for table, fields in TABLES.items():
        yield table, ["subject", *fields.split()]
    for record in _synthetic(size, seed):
        for table, fields in TABLES.items():
            for row in [record] if table == "people" else record[table]:
                yield table, [record["id"], *[str(row[k]) for k in fields.split()]]


def export_sample(path: Path, *, size=SIZE, seed=SEED):
    """Create a new, self-contained synthetic-only directory, never overwrite an export."""
    path = Path(path)
    lines = _lines(size, seed)
    _validate(size, seed)
    path.mkdir(mode=0o700)
    with ExitStack() as stack:
        writers = {
            name: csv.writer(
                stack.enter_context((path / f"{name}.csv").open("x", newline="", encoding="ascii")),
                lineterminator="\n",
            )
            for name in ("manifest", *TABLES)
        }
        for name, fields in lines:
            writers[name].writerow(fields)


def load_sample(path: Path, *, size=SIZE, seed=SEED):
    """Read back only the exact versioned fixture. Reject unrelated or modified input."""
    _validate(size, seed)
    path = Path(path)
    names = ("manifest", *TABLES)
    paths = {name: path / f"{name}.csv" for name in names}
    if (
        path.is_symlink()
        or set(path.iterdir()) != set(paths.values())
        or any(p.is_symlink() or not p.is_file() for p in paths.values())
    ):
        raise ValueError("Expected exactly the synthetic CSV tables")
    people = []
    with ExitStack() as stack:
        files = {name: stack.enter_context(p.open("rb")) for name, p in paths.items()}
        for name, expected in _lines(size, seed):
            # The v1 vocabulary is restricted to ASCII tokens, without delimiters or quoting.
            canonical = (",".join(expected) + "\n").encode("ascii")
            data = files[name].read(len(canonical))
            if data != canonical:
                raise ValueError(f"Unexpected synthetic table or manifest: {name}")
            if name == "manifest" or expected[0] == "subject":
                continue
            subject, *values = next(csv.reader([data.decode("ascii")]))
            row = {
                k: int(v) if k in NUMBERS else v
                for k, v in zip(TABLES[name].split(), values, strict=True)
            }
            if name == "people":
                people.append({"id": subject, **row, **{k: [] for k in TABLES if k != "people"}})
            else:
                people[-1][name].append(row)
        if any(f.read(1) for f in files.values()):
            raise ValueError("Unexpected trailing records")
    return people
