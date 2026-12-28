"""Read-only review of a finite, explicit graph of anonymized access snapshots."""

import json
import re
import sys
from collections import deque
from dataclasses import dataclass

ATOM = re.compile(r"P[0-9]{3}\.A[0-9]{3}\.R[0-9]{3}")
STATE = re.compile(r"S[0-9]{3}")
EDGE = re.compile(r"E[0-9]{3}")
DEFAULT_WORK, MAX_WORK = 8192, 50000


class Invalid(ValueError):
    pass


class Limit(Exception):
    pass


def require(ok):
    if not ok:
        raise Invalid("invalid_review")


def names(raw, pattern, limit):
    require(type(raw) is list and len(raw) <= limit)
    require(all(type(key) is str and pattern.fullmatch(key) for key in raw))
    require(len(raw) == len(set(raw)))
    return sorted(raw)


@dataclass(frozen=True)
class Snapshot:
    # All possible discrepancy sets lie between these two bit masks.
    definite: int
    possible: int
    unknown: dict


class Graph:
    def __init__(self, data):
        require(
            type(data) is dict
            and data.keys() == {"schema", "scope", "required", "start", "goals", "states", "edges"}
        )
        require(data["schema"] == "transition-review/1")
        scope = names(data["scope"], ATOM, 128)
        require(scope)
        self.bits = {name: 1 << i for i, name in enumerate(scope)}
        self.need = self.mask(data["required"])
        states = data["states"]
        require(type(states) is dict and 1 <= len(states) <= 96)
        self.nodes = {}
        for key in names(list(states), STATE, 96):
            item = states[key]
            require(type(item) is dict and item.keys() == {"readable", "unreadable", "unknown"})
            unknown = item["unknown"]
            require(type(unknown) is dict and len(unknown) <= len(scope))
            require(all(code in ("timeout", "missing", "conflict") for code in unknown.values()))
            yes, no = self.mask(item["readable"]), self.mask(item["unreadable"])
            maybe = self.mask(list(unknown))
            require(not (yes & no or yes & maybe or no & maybe))
            require((yes | no | maybe).bit_count() == len(scope))
            bad = (yes ^ self.need) & ~maybe
            self.nodes[key] = Snapshot(bad, bad | maybe, dict(sorted(unknown.items())))
        self.start = data["start"]
        self.goals = set(names(data["goals"], STATE, 96))
        require(type(self.start) is str and self.start in self.nodes)
        require(self.goals and self.goals <= self.nodes.keys())
        self.out = {key: [] for key in self.nodes}
        edges = data["edges"]
        require(type(edges) is list and len(edges) <= 256)
        used = set()
        for item in edges:
            require(type(item) is dict and item.keys() == {"id", "from", "to"})
            edge, src, dst = item["id"], item["from"], item["to"]
            require(type(edge) is str and EDGE.fullmatch(edge) and edge not in used)
            require(all(type(v) is str and v in self.nodes for v in (src, dst)))
            self.out[src].append((edge, dst))
            used.add(edge)
        for edges in self.out.values():
            edges.sort()

    def mask(self, raw):
        keys = names(raw, ATOM, len(self.bits))
        require(all(key in self.bits for key in keys))
        return sum(self.bits[key] for key in keys)

    def items(self, mask):
        return [key for key, bit in self.bits.items() if bit & mask]

    def evidence(self, key):
        node = self.nodes[key]
        return {
            "state": key,
            "missing": self.items(node.definite & self.need),
            "extra": self.items(node.definite & ~self.need),
            "unknown": node.unknown,
        }

    def trace(self, path):
        if path is None:
            return None
        steps = []
        src = self.start
        complete = not self.nodes[src].unknown
        # A known-good item followed later by a known discrepancy proves harm
        # somewhere in that interval, even if its exact first step is unknown.
        history = [src]
        conflict = None
        for edge, dst in path:
            a, b = self.nodes[src], self.nodes[dst]
            complete &= not b.unknown
            gained = b.definite & ~a.possible
            closed = a.definite & ~b.possible
            steps.append(
                {
                    "edge": edge,
                    **self.evidence(dst),
                    "new_extra": self.items(gained & ~self.need),
                    "lost_required": self.items(gained & self.need),
                    "removed_extra": self.items(closed & ~self.need),
                    "restored_required": self.items(closed & self.need),
                }
            )
            if conflict is None:
                for old in reversed(history):
                    harm = self.items(b.definite & ~self.nodes[old].possible)
                    if harm:
                        conflict = {"from": old, "to": dst, "item": harm[0]}
                        break
            src = dst
            history.append(src)
        return {
            "length": len(path),
            "complete": complete,
            "first_conflict": conflict,
            "steps": steps,
        }


@dataclass
class Work:
    budget: int
    states: int = 0
    scans: int = 0

    def charge(self, *, edge=False):
        if self.states + self.scans >= self.budget:
            raise Limit
        if edge:
            self.scans += 1
        else:
            self.states += 1


def unwind(parent, key):
    steps = []
    while parent[key] is not None:
        previous, edge = parent[key]
        steps.append((edge, key[0]))
        key = previous
    return steps[::-1]


def search(g, work, mode):
    """BFS over complete safe paths, possible paths, or endpoint-only comparisons."""
    start = g.nodes[g.start]
    if mode == "verified" and start.unknown:
        return None, None, {}
    first = (g.start, start.possible if mode == "possible" else 0)
    work.charge()
    parent = {first: None}
    queue = deque([(first, 0)])
    best = harmful = None
    while queue:
        key, depth = queue.popleft()
        src, tag = key
        a = g.nodes[src]
        if best is not None and depth > len(best):
            break
        if src in g.goals and not a.definite and (mode == "possible" or not a.unknown):
            path = unwind(parent, key)
            if best is None:
                best = path
            if mode != "endpoint":
                break
            if tag:
                harmful = path
                break
        if best is not None:
            continue
        for edge, dst in g.out[src]:
            work.charge(edge=True)
            b = g.nodes[dst]
            if mode == "verified":
                if b.unknown or b.definite & ~a.definite:
                    continue
                next_tag = 0
            elif mode == "possible":
                # A discrepancy can persist only if no earlier state ruled it out.
                next_tag = tag & b.possible
                if b.definite & ~next_tag:
                    continue
            else:
                # Keep one additional label to reveal an equally short harmful order.
                next_tag = bool(tag or b.definite & ~a.possible)
            child = (dst, next_tag)
            if child not in parent:
                work.charge()
                parent[child] = key, edge
                queue.append((child, depth + 1))
    reached = {}
    if mode == "endpoint" and best is None:
        for key in parent:
            if key[0] in g.goals and key[0] not in reached:
                reached[key[0]] = unwind(parent, key)
    return best, harmful, reached


def review(data, *, budget=DEFAULT_WORK):
    """Never return a plan if a search exhausted its work budget."""
    require(type(budget) is int and 1 <= budget <= MAX_WORK)
    g = Graph(data)
    work = Work(budget)
    out = {
        "schema": "transition-review-result/1",
        "initial": g.evidence(g.start),
        "plan": None,
        "endpoint_only": None,
        "harmful_tie": None,
        "needs_evidence": None,
        "minimum_proved": False,
    }
    try:
        end, harmful, reached = search(g, work, "endpoint")
        safe, _, _ = search(g, work, "verified")
        possible = safe
        if any(s.unknown for s in g.nodes.values()):
            possible, _, _ = search(g, work, "possible")
    except Limit:
        out.update(status="budget", reason="work_limit")
    else:
        out["endpoint_only"] = g.trace(end)
        if harmful != end:
            out["harmful_tie"] = g.trace(harmful)
        if safe is not None:
            out["plan"] = g.trace(safe)
            if len(possible) < len(safe):
                out.update(status="verified", reason="shorter_path_needs_evidence")
                out["needs_evidence"] = g.trace(possible)
            else:
                out.update(status="verified", reason="minimum", minimum_proved=True)
        elif possible is not None:
            out.update(status="unknown", reason="needs_evidence")
            out["needs_evidence"] = g.trace(possible)
        else:
            out.update(status="infeasible", reason="intermediate_conflict")
            if end is None:
                # The endpoint search exhausted all reachable states.
                targets = sorted(reached)
                out["reachable_goals"] = [g.evidence(t) for t in targets]
                if not targets:
                    out["reason"] = "no_reachable_goal"
                elif all(g.nodes[t].definite for t in targets):
                    out["reason"] = "goals_mismatch"
                else:
                    goal = next(t for t in targets if not g.nodes[t].definite)
                    out["blocked_path"] = g.trace(reached[goal])
    out["work"] = {"budget": budget, "labels": work.states, "edge_scans": work.scans}
    return out


def unique(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj))
    return obj


def main():
    try:
        raw = sys.stdin.buffer.read(524289)
        require(len(raw) <= 524288 and len(sys.argv) == 1)
        result = review(json.loads(raw.decode("utf-8"), object_pairs_hook=unique))
    except (ValueError, RecursionError):
        print('{"status":"invalid","reason":"invalid_review"}')
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0 if result["status"] == "verified" else 1


if __name__ == "__main__":
    sys.exit(main())
