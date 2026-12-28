"""Four illustrations and a finite five-day experiment, separate from the roster."""

from itertools import product

DAYS = 5


def post(duty, area, start, end, kind="primary"):
    return {"kind": kind, "duty": duty, "region": area, "start": start, "end": end}


def grant(source, role, area, start, end, via="direct"):
    return {"source": source, "via": via, "role": role, "scope": area, "start": start, "end": end}


def examples():
    for key, name, terms in (
        ("C01", "renewal_gap", [(0, 3), (5, 8), (10, 12)]),
        ("C02", "handoff", [(0, 3), (3, 8), (8, 12)]),
    ):
        yield {
            "kind": name,
            "focus": [1, 2],
            "id": key,
            "status": "active",
            "posts": [post("summary", "east", 0, 12)],
            "grants": [
                grant(1, "board", "east", -30, 12),
                grant(2, "board", "east", -30, 12, "group"),
                *(grant(3, "service", "east", a, b, "group") for a, b in terms),
            ],
        }
    yield {
        "kind": "future_cover",
        "focus": [1],
        "id": "C03",
        "status": "active",
        "posts": [post("track", "east", -5, 4), post("summary", "north", 6, 10, "relief")],
        "grants": [grant(1, "board", "north", -5, 8), grant(2, "orders", "east", -5, 4, "group")],
    }
    yield {
        "kind": "scope_change",
        "focus": [1],
        "id": "C04",
        "status": "active",
        "posts": [
            post("summary", "east", -3, 4),
            post("summary", "north", 4, 8, "relief"),
            post("summary", "east", 8, 12),
        ],
        "grants": [
            grant(1, "board", "east", 4, 8),
            grant(2, "board", "east", -3, 4, "group"),
            grant(3, "board", "north", 4, 8, "group"),
        ],
    }


def windows(mask):
    """Read low to high bits as days. Emit each maximal run exactly once."""
    start = None
    for day in range(DAYS + 1):
        if mask & (1 << day):
            if start is None:
                start = day
        elif start is not None:
            yield start, day
            start = None


def grid():
    # All nonempty north tasks, all day-zero selected grants, every backup (including absent).
    limit = 1 << DAYS
    for task, selected, backup in product(range(1, limit), range(1, limit, 2), range(limit)):
        group, record = schedule(task, selected, backup)
        yield group, record, (task, selected, backup)


def schedule(task, selected, backup):
    duty, first, other = [list(windows(mask)) for mask in (task, selected, backup)]
    if max(map(len, (duty, first, other))) > 1:
        group = "split"
    elif any(part and part[0][0] for part in (duty, first, other)):
        group = "delayed"
    else:
        group = "prefix_only"
    # An unrelated, fully covered east job holds the same horizon for all rows.
    record = {
        "id": "Grid",
        "status": "active",
        "posts": [
            post("track", "east", 0, DAYS),
            *(post("summary", "north", a, b, "relief") for a, b in duty),
        ],
        "grants": [
            *(grant(1, "board", "north", a, b) for a, b in first),
            *(grant(2, "board", "north", a, b, "group") for a, b in other),
            grant(3, "orders", "east", 0, DAYS),
        ],
    }
    return group, record
