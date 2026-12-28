"""Synthetic source IDs model independent assignments to one employee per example."""

from research.withdrawal_calendar.fixtures import grant, post


def _case(key, kind, posts, grants):
    return {"id": key, "kind": kind, "status": "active", "posts": posts, "grants": grants}


def _copies(first, count, role, region, *windows):
    return [
        grant(i, role, region, a, b, "group")
        for i in range(first, first + count)
        for a, b in windows
    ]


def examples(*, scale=None):
    """Use the same five designs at small scales for comparison with exhaustive search."""
    n = 32 if scale is None else scale
    yield _case(
        "D01",
        "duplicates",
        [post("summary", "east", 0, 10)],
        _copies(1, n, "board", "east", (0, 10)),
    )
    m = 12 if scale is None else scale
    yield _case(
        "D02",
        "regional_relief",
        [
            post("summary", "east", 0, 4),
            post("summary", "north", 4, 8, "relief"),
            post("summary", "east", 8, 12),
            post("summary", "north", 12, 14, "relief"),
        ],
        _copies(1, m, "board", "east", (0, 4), (8, 12))
        + _copies(1 + m, m, "board", "east", (0, 8))
        + _copies(1 + 2 * m, m, "board", "east", (4, 12))
        + _copies(1 + 3 * m, m, "board", "north", (4, 8)),
    )
    yield _case(
        "D03",
        "payment_conflict",
        [post("verify", "north", 0, 7)],
        _copies(1, n, "checker", "north", (0, 7)) + _copies(1 + n, n, "maker", "north", (2, 6)),
    )
    days = 63 if scale is None else scale
    yield _case(
        "D04",
        "independent_days",
        [post("track", "east", 0, days)],
        [grant(1, "orders", "east", 0, days)]
        + [grant(i, "board", "east", i - 2, i - 1, "group") for i in range(2, days + 2)],
    )
    yield _case(
        "D05",
        "overlapping_handoffs",
        [post("summary", "east", 0, n + 1)],
        [grant(i, "board", "east", 0, i, "group") for i in range(1, n + 1)]
        + [grant(n + i, "board", "east", i, n + 1, "group") for i in range(1, n + 1)],
    )


def staggered(n=32, *, interleaved=False):
    """Two rounds of n shifts. The backup rotates one position on its second round."""
    grants = []
    for i in range(n):
        first, second = (2 * i + 1, 2 * i + 2) if interleaved else (i + 1, n + i + 1)
        for source, position in ((first, i), (second, (i + 1) % n)):
            day = n + position
            grants.extend(_copies(source, 1, "board", "east", (i, i + 1), (day, day + 1)))
    return _case("D06", "staggered_backups", [post("summary", "east", 0, 2 * n)], grants)
