"""Read-only sale.order audit. The caller supplies an authenticated, user-scoped transport.

The only writable code in the study provisions a disposable ERP outside this module.
Scope here is a bounded list of approved canary quotations, not arbitrary record discovery.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass


class EvidenceError(ValueError):
    """A failed or incomplete check is not a negative permission observation."""


class AccessDenied(Exception):
    """Only a structured model AccessError may map to this exception."""


def _ids(values):
    if (
        not isinstance(values, (tuple, list))
        or not values
        or any(type(i) is not int or i <= 0 for i in values)
        or len(values) != len(set(values))
    ):
        raise EvidenceError("Expected distinct positive ids")
    return list(values)


@dataclass(frozen=True)
class Reader:
    execute: Callable
    companies: Sequence[int]
    records: Mapping[str, int]

    def _context(self, active):
        companies = _ids(list(self.companies))
        selected = _ids(active)
        if not set(selected).issubset(companies):
            raise EvidenceError("Company outside the approved inventory")
        if (
            not self.records
            or len(self.records) > 500
            or any(not isinstance(k, str) or not k for k in self.records)
        ):
            raise EvidenceError("Expected 1–500 labelled controls")
        _ids(list(self.records.values()))
        return {"context": {"allowed_company_ids": selected}}

    def search(self, active):
        """Return only known record labels in this context. No open-ended queries."""
        kw = self._context(active)
        domain = [("id", "in", list(self.records.values()))]
        try:
            rows = self.execute("sale.order", "search", [domain], kw)
        except AccessDenied:
            return [], "model_denied"
        if not isinstance(rows, list) or (
            rows and not set(_ids(rows)) <= set(self.records.values())
        ):
            raise EvidenceError("Unexpected search response")
        return [k for k, v in self.records.items() if v in rows], "ok"

    def read_one(self, key):
        """Resolve access to the actual state field separately from listing the id."""
        kw = self._context(list(self.companies))
        rid = self.records[key]
        try:
            rows = self.execute("sale.order", "read", [[rid], ["state"]], kw)
        except AccessDenied:
            return False
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise EvidenceError("Missing or ambiguous quotation")
        row = rows[0]
        if (
            set(row) != {"id", "state"}
            or type(row["id"]) is not int
            or row["id"] != rid
            or row["state"] != "draft"
        ):
            raise EvidenceError("Wrong record or changed canary state")
        return True


def reconcile(required, allowed, inventory, listed, reads):
    """Check an exact inventory. Preserve unknowns and search/read disagreements."""
    keys = set(inventory)
    if not keys or len(keys) != len(inventory) or not set(required) <= set(allowed) <= keys:
        raise EvidenceError("Invalid task boundary")
    if not set(reads) <= keys or any(v is not None and type(v) is not bool for v in reads.values()):
        raise EvidenceError("Unknown label or invalid verdict")
    if listed is not None and (not set(listed) <= keys or len(set(listed)) != len(listed)):
        raise EvidenceError("Invalid listing")
    seen = {k for k in keys if reads.get(k) is True}
    blocked = {k for k in keys if reads.get(k) is False}
    unknown = keys - seen - blocked
    conflict = set() if listed is None else ((seen - set(listed)) | (blocked & set(listed)))
    extra = seen - set(allowed)
    missing = set(required) & blocked
    review = listed is None or bool(conflict or unknown)
    return {
        "extra": sorted(extra),
        "missing": sorted(missing),
        "unknown": sorted(unknown),
        "disagree": sorted(conflict),
        "status": "review" if review else "change" if extra or missing else "match",
    }
