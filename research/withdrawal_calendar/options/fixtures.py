"""Append two short decision examples, keeping the four published schedules intact."""

from research.withdrawal_calendar.fixtures import examples as original_examples
from research.withdrawal_calendar.fixtures import grant, post


def examples():
    yield from original_examples()
    yield {
        "id": "C05",
        "kind": "optional_trade",
        "focus": [1, 2, 3],
        "status": "active",
        "posts": [post("track", "east", -5, 10)],
        "grants": [
            grant(1, "orders", "east", -5, 10),
            grant(2, "order_admin", "east", -5, 4, "group"),
            grant(2, "order_admin", "east", 6, 10, "group"),
            grant(3, "orders", "east", 4, 6, "group"),
        ],
    }
    yield {
        "id": "C06",
        "kind": "conflict_trade",
        "focus": [1, 2],
        "status": "active",
        "posts": [post("verify", "north", -2, 7)],
        "grants": [
            grant(1, "checker", "north", -2, 7),
            grant(2, "maker", "north", 2, 6, "group"),
        ],
    }


def controls():
    """Five shapes per source. The overlapping shape deliberately duplicates full coverage."""
    from itertools import product

    windows = (((0, 6),), ((0, 4),), ((2, 6),), ((0, 2), (4, 6)), ((0, 4), (2, 6)))
    for duty, roles in (
        ("summary", ("board", "board", "board")),
        ("track", ("orders", "order_admin", "board")),
        ("settle", ("settle", "maker", "checker")),
        ("verify", ("checker", "maker", "settle")),
    ):
        for dates in product(windows, repeat=3):
            yield {
                "id": "Control",
                "status": "active",
                "posts": [post(duty, "east", 0, 6)],
                "grants": [
                    grant(i, role, "east", a, b, "group" if i == 2 else "direct")
                    for i, (role, parts) in enumerate(zip(roles, dates, strict=True), 1)
                    for a, b in parts
                ],
            }
