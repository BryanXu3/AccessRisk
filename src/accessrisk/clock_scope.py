"""Conservative candidate paths for replaying the V3 IAM clock uncertainty rule."""

from collections import defaultdict


def _reachable(start: str, graph: dict[str, set[str]]) -> set[str]:
    found = {start}
    pending = [start]
    while pending:
        for node in graph.get(pending.pop(), ()):
            if node not in found:
                found.add(node)
                pending.append(node)
    return found


def clock_candidates(
    edges, *, tenant, subject, asset, event_ms, known_ms, uncertainty_ms
) -> tuple[frozenset[str], frozenset[str]]:
    """Select visible near-time IAM changes, then those on a possible subject-to-asset walk.

    Inputs are the same validated records used by TemporalAccess. Keep removals and superseded
    links in the candidate graph so a just-revoked path is still considered. This graph never
    grants permission. V3 treats the trusted permits catalog as connectivity, not an IAM clock.
    """
    forward, reverse = defaultdict(set), defaultdict(set)
    nearby = {}
    for row in edges:
        if row["tenant"] != tenant or row["seen_ms"] > known_ms:
            continue
        if row["event_ms"] > event_ms + uncertainty_ms:
            continue
        src, dst = row["src"], row["dst"]
        forward[src].add(dst)
        reverse[dst].add(src)
        if row["source"] != "permits" and row["event_ms"] >= event_ms - uncertainty_ms:
            nearby[row["id"]] = (src, dst)
    if not nearby:
        return frozenset(), frozenset()
    from_subject = _reachable(subject, forward)
    to_asset = _reachable(asset, reverse)
    relevant = frozenset(
        key for key, (src, dst) in nearby.items() if src in from_subject and dst in to_asset
    )
    return frozenset(nearby), relevant
