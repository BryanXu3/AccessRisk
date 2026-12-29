"""Reference checks using explicit sets of matching settings and independent fault models."""


def require(condition):
    if not condition:
        raise ValueError("Independent audit check failed")


def frontier(rows, target):
    """Visit every reachable agreement set. Equal sets have identical continuations."""
    initial = frozenset(range(len(rows)))
    answers = [
        frozenset(i for i, row in enumerate(rows) if row[c] == state)
        for c, state in enumerate(rows[target])
    ]
    level = {initial}
    visited = set(level)
    best = [len(rows) - 1]
    while frozenset({target}) not in visited:
        level = {a & b for a in level for b in answers} - visited
        require(level)
        visited.update(level)
        best.append(min(map(len, level)) - 1)
    return {"best_remaining": best, "agreement_sets_visited": len(visited)}


def binary_bound(rows, target):
    """Nine single-bit changes force nine disjoint checks when F and D are merged."""
    goal = rows[target]
    differences = []
    for bit in range(1, 10):
        other = rows[target ^ (1 << bit)]
        diff = {i for i in range(28) if (other[i] == "V") != (goal[i] == "V")}
        require(diff and all(diff.isdisjoint(old) for old in differences))
        differences.append(diff)
    return len(differences)


def stress(rows, target, order):
    """Flip one visible/hidden result, without pretending it came from a database."""
    goal = rows[target]
    escaped = []
    for i in range(28):
        altered = goal[:i] + ("F" if goal[i] == "V" else "V") + goal[i + 1 :]
        require(altered not in rows)
        if all(altered[j] == goal[j] for j in order):
            escaped.append(i)
    require(len(escaped) == 28 - len(order))
    return {
        "synthetic_single_visibility_flips": 28,
        "missed_after_paired": len(escaped),
        "undetected_indices": escaped,
    }


def check(rows, target, order, strategies):
    require(len(rows) == 1024 and target == 497)
    require(rows[target] == "VVVVVVD" + "FFFFFFD" * 3)
    exact = frontier(rows, target)
    require(exact["best_remaining"] == strategies["paired"]["remaining"])
    require(exact["best_remaining"] == strategies["sparse"]["remaining"])
    require(strategies["sparse"]["visible_on_target"] == ["east.order_id"])
    # For every possible setting count the first divergent answer directly.
    hits = [0] * (len(order) + 1)
    for code, row in enumerate(rows):
        mismatch = next((k for k, i in enumerate(order, 1) if row[i] != rows[target][i]), 0)
        require(bool(mismatch) == (code != target))
        hits[mismatch] += 1
    require(hits[0] == 1)
    bound = binary_bound(rows, target)
    require(strategies["binary"]["first_unique"] == bound)
    return {
        **exact,
        "first_divergence_counts": hits[1:],
        "binary_lower_bound": bound,
        "stress": stress(rows, target, order),
    }
