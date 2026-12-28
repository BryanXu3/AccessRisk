"""Synthetic schedules for comparing group orders under identical search budgets."""

from itertools import product

from research.withdrawal_calendar.compact import frontier
from research.withdrawal_calendar.fixtures import grant, post


def single_span():
    """One unique required group and fifteen independent overgrants on the same interval."""
    assignments = product(
        ("board", "orders", "contacts", "audit"), ("east", "north", "west", "south")
    )
    return {
        "id": "D07",
        "kind": "single_span",
        "status": "active",
        "posts": [post("summary", "east", 0, 7)],
        "grants": [
            grant(i, role, area, 0, 7, "group") for i, (role, area) in enumerate(assignments, 1)
        ],
    }


def rotating_desks():
    """Two rotations of five days in the east and two relief days in the north."""
    posts, grants = [], []
    for start, end, area in ((0, 5, "east"), (5, 7, "north"), (7, 12, "east"), (12, 14, "north")):
        posts += [post("verify", area, start, end), post("track", area, start, end, "relief")]
        # The last north approval window ends one day before the scheduled duty.
        source = 1 if area == "east" else 2
        grants.append(grant(source, "checker", area, start, min(13, end), "group"))
        for day in range(start, end):
            grants += [
                grant(3 + day, "maker", area, day, day + 1, "group"),
                grant(17 + day, "order_admin", area, day, day + 1, "group"),
                grant(31 + day, "orders", area, day, day + 1),
            ]
            if area == "east":
                board = 45 + 5 * (day // 7) + day % 7
                grants.append(grant(board, "board", area, day, day + 1, "group"))
    return {
        "id": "D08",
        "kind": "rotating_desks",
        "status": "active",
        "posts": posts,
        "grants": grants,
    }


def examples():
    yield from frontier.examples()
    yield single_span()
    yield rotating_desks()
