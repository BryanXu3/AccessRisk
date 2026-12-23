"""Fixed-budget retrieval of historical denials under APPROVAL_PROTOCOL.md."""

import warnings
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from operator import itemgetter
from pathlib import Path

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import OneHotEncoder
from threadpoolctl import threadpool_limits

PROTOCOL_SHA256 = "32b10412eb832054cf0ad102f98dc7f62f6139bc33ec3f3cc645e60c16bf0525"
ARFF_SHA256 = "4f33c09f3612b5de1294ca664eec7fd1bb56a94b05d0352219794a37e4acc8cc"
ROWS, DENIED = 32769, 1897
SEEDS = (1213, 1214, 1215, 1216, 1217)
FOLDS = 5
BUDGETS = (5, 10, 20)
SCHEMES = ("row", "manager", "resource")
COLUMNS = (
    "RESOURCE",
    "MGR_ID",
    "ROLE_ROLLUP_1",
    "ROLE_ROLLUP_2",
    "ROLE_DEPTNAME",
    "ROLE_TITLE",
    "ROLE_FAMILY_DESC",
    "ROLE_FAMILY",
    "ROLE_CODE",
)
Row = tuple[str, ...]


def _fields(*names: str) -> itemgetter:
    return itemgetter(*(COLUMNS.index(name) for name in names))


KEYS = {
    "peer": _fields("ROLE_DEPTNAME", "ROLE_CODE"),
    "manager": _fields("MGR_ID"),
    "resource": _fields("RESOURCE"),
    "peer_resource": _fields("ROLE_DEPTNAME", "ROLE_CODE", "RESOURCE"),
}
JOINT = _fields(
    "MGR_ID",
    "RESOURCE",
    "ROLE_ROLLUP_1",
    "ROLE_ROLLUP_2",
    "ROLE_DEPTNAME",
    "ROLE_FAMILY_DESC",
    "ROLE_FAMILY",
    "ROLE_CODE",
)
METHODS = ("random", *KEYS, "joint")


def _parse_arff(raw: bytes) -> tuple[list[Row], np.ndarray]:
    """Accept only the specified dense ARFF layout and nominal decimal fields."""
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("Expected ASCII ARFF") from None
    header, marker, data = text.partition("\n@data\n")
    lines = header.split("\n")
    if (
        not marker
        or lines[:2] != ["@relation amazon-employee-access", ""]
        or len(lines) != len(COLUMNS) + 4
        or lines[-1] != ""
    ):
        raise ValueError("Invalid ARFF header")
    domains = []
    for name, line in zip((*COLUMNS, "target"), lines[2:-1], strict=True):
        prefix = f"@attribute {name} {{"
        if not line.startswith(prefix) or not line.endswith("}"):
            raise ValueError("Unexpected ARFF attributes")
        values = [part.strip() for part in line[len(prefix) : -1].split(",")]
        if len(set(values)) != len(values) or not all(s.isdecimal() for s in values):
            raise ValueError("Invalid nominal domain")
        domains.append(set(values))
    if domains[-1] != {"0", "1"}:
        raise ValueError("Invalid target domain")

    records = data.split("\n")
    if len(records) != ROWS + 1 or records[-1] != "":
        raise ValueError("Unexpected ARFF row count or terminator")
    rows = []
    denied = np.empty(ROWS, dtype=np.int8)
    for i, line in enumerate(records[:-1]):
        values = tuple(part.strip() for part in line.split(","))
        if len(values) != len(domains) or any(
            value not in domain for value, domain in zip(values, domains, strict=True)
        ):
            raise ValueError("Invalid dense ARFF record")
        rows.append(values[:-1])
        denied[i] = values[-1] == "0"
    if int(denied.sum()) != DENIED or len(set(rows)) != ROWS:
        raise ValueError("Unexpected label counts or duplicate input rows")
    title_role = _fields("ROLE_TITLE", "ROLE_CODE")
    if len(set(map(title_role, rows))) != 343 or any(
        len(set(map(_fields(name), rows))) != 343 for name in ("ROLE_TITLE", "ROLE_CODE")
    ):
        raise ValueError("Unexpected role title and code mapping")
    return rows, denied


def load_inputs(root: Path) -> tuple[list[Row], np.ndarray]:
    protocol = (root / "project-docs/APPROVAL_PROTOCOL.md").read_bytes()
    if sha256(protocol).hexdigest() != PROTOCOL_SHA256:
        raise ValueError("Protocol SHA-256 mismatch")
    raw = (root / "data/openml-4135/Amazon_employee_access.arff").read_bytes()
    if sha256(raw).hexdigest() != ARFF_SHA256:
        raise ValueError("ARFF SHA-256 mismatch")
    return _parse_arff(raw)


def assign_folds(rows: list[Row], scheme: str, seed: int) -> np.ndarray:
    if scheme not in SCHEMES:
        raise ValueError("Unknown split")
    keys = map(str, range(len(rows))) if scheme == "row" else map(KEYS[scheme], rows)
    return np.fromiter(
        (
            int.from_bytes(sha256(f"{seed}|{scheme}|{k}".encode("ascii")).digest(), "big") % FOLDS
            for k in keys
        ),
        dtype=np.int8,
    )


def allocate(sizes: list[int], percent: int) -> list[int]:
    """Distribute the unallocated slots using exact remainders and fold order."""
    if percent not in BUDGETS or any(n < 0 for n in sizes):
        raise ValueError("Invalid budget or fold size")
    slots = [n * percent // 100 for n in sizes]
    extra = sum(sizes) * percent // 100 - sum(slots)
    order = sorted(range(len(sizes)), key=lambda i: (-(sizes[i] * percent % 100), i))
    for i in order[:extra]:
        slots[i] += 1
    return slots


def _joint(train: list[Row], y_train: np.ndarray, test: list[Row]) -> np.ndarray:
    encoder = OneHotEncoder(handle_unknown="ignore")
    x_train = encoder.fit_transform([JOINT(row) for row in train])
    x_test = encoder.transform([JOINT(row) for row in test])
    # The default L2 penalty works with both pre- and post-deprecation sklearn APIs.
    model = LogisticRegression(
        solver="liblinear",
        C=1.0,
        fit_intercept=True,
        class_weight=None,
        tol=1e-8,
        max_iter=1000,
        random_state=1213,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        try:
            model.fit(x_train, y_train)
        except ConvergenceWarning as exc:
            raise RuntimeError("Joint model did not converge") from exc
    if np.any(model.n_iter_ >= model.max_iter):
        raise RuntimeError("Joint model reached its iteration limit")
    return model.predict_proba(x_test)[:, 1]


def score_fold(train: list[Row], y_train: np.ndarray, test: list[Row]) -> tuple[dict, dict]:
    if y_train.shape != (len(train),) or set(np.unique(y_train)) != {0, 1} or not test:
        raise ValueError("Expected two training classes and a nonempty test fold")
    denied = [row for row, y in zip(train, y_train, strict=True) if y]
    prior = len(denied) / len(train)
    scores = {"random": np.zeros(len(test))}
    seen = {}
    for method, key in KEYS.items():
        totals, negatives = Counter(map(key, train)), Counter(map(key, denied))
        test_keys = list(map(key, test))
        seen[method] = sum(k in totals for k in test_keys)
        scores[method] = np.array(
            [
                (negatives[k] + 20 * prior) / (totals[k] + 20) if k in totals else prior
                for k in test_keys
            ]
        )
    scores["joint"] = _joint(train, y_train, test)
    for method, values in scores.items():
        if values.shape != (len(test),) or not np.all((0 <= values) & (values <= 1)):
            raise ValueError("Invalid denial scores")
        scores[method] = np.round(values, decimals=6)
    return scores, seen


@dataclass(frozen=True)
class Hits:
    expected: Fraction = Fraction(0)
    low: int = 0
    high: int = 0

    def __add__(self, other: "Hits") -> "Hits":
        return Hits(self.expected + other.expected, self.low + other.low, self.high + other.high)


def count_hits(scores: np.ndarray, denied: np.ndarray, slots: int) -> Hits:
    if scores.ndim != 1 or scores.shape != denied.shape or not 0 <= slots <= len(scores):
        raise ValueError("Invalid score or budget dimensions")
    if not slots:
        return Hits()
    cutoff = np.partition(scores, -slots)[-slots]
    above, tied = scores > cutoff, scores == cutoff
    remaining = slots - int(above.sum())
    certain = int(denied[above].sum())
    t, d = int(tied.sum()), int(denied[tied].sum())
    return Hits(
        certain + Fraction(remaining * d, t),
        certain + max(0, remaining - (t - d)),
        certain + min(remaining, d),
    )


def _run_round(rows: list[Row], denied: np.ndarray, scheme: str, seed: int) -> tuple[dict, dict]:
    folds = assign_folds(rows, scheme, seed)
    sizes = np.bincount(folds, minlength=FOLDS).tolist()
    if len(sizes) != FOLDS or min(sizes) == 0 or sum(sizes) != len(rows):
        raise RuntimeError("Invalid fold partition")
    slots = {p: allocate(sizes, p) for p in BUDGETS}
    totals = {p: {m: Hits() for m in METHODS} for p in BUDGETS}
    coverage = Counter()
    for fold in range(FOLDS):
        train_ids, test_ids = np.flatnonzero(folds != fold), np.flatnonzero(folds == fold)
        train, test = [rows[i] for i in train_ids], [rows[i] for i in test_ids]
        if scheme != "row":
            key = KEYS[scheme]
            if not set(map(key, train)).isdisjoint(map(key, test)):
                raise RuntimeError("Training and test groups overlap")
        scores, seen = score_fold(train, denied[train_ids], test)
        coverage.update(seen)
        y_test = denied[test_ids]
        for p in BUDGETS:
            for method, values in scores.items():
                totals[p][method] += count_hits(values, y_test, slots[p][fold])
    return dict(coverage), totals


def _split_summary(rows: list[Row], denied: np.ndarray, scheme: str) -> dict:
    runs = [_run_round(rows, denied, scheme, seed) for seed in SEEDS]
    budgets = {}
    for p in BUDGETS:
        methods = {}
        for name in METHODS:
            hits = [totals[p][name] for _, totals in runs]
            series = [float(round(h.expected, 6)) for h in hits]
            methods[name] = {
                "hits": series[0],
                "low": hits[0].low,
                "high": hits[0].high,
                "series": series,
            }
        budgets[str(p)] = {"slots": len(rows) * p // 100, "methods": methods}
    return {"seen": {name: runs[0][0][name] for name in KEYS}, "budgets": budgets}


def study(root: Path) -> dict:
    rows, denied = load_inputs(root)
    with threadpool_limits(limits=1):
        splits = {scheme: _split_summary(rows, denied, scheme) for scheme in SCHEMES}
    return {
        "schema": "approval-queue/v1",
        "rows": len(rows),
        "denied": int(denied.sum()),
        "approved": len(rows) - int(denied.sum()),
        "seeds": list(SEEDS),
        "folds": FOLDS,
        "splits": splits,
    }
