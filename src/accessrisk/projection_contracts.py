"""Manually specified data-owner requirements for the synthetic tasks.

The IAM policy fixes the fields. These checks fix their meaning at the time of review.
No approved values are derived from the current database, role names, or prior usage.
"""

from __future__ import annotations

import hashlib
import json
from typing import NamedTuple

from .enterprise_fixture import PERMITTED_FIELDS


class Promise(NamedTuple):
    type: str
    level: int
    protection: str = "plain"
    transform: str = "source"
    upstream: tuple[str, ...] = ()


OPERATIONS = {
    "order_lookup": ("oms", "view", False),
    "order_export": ("oms", "export", True),
    "order_summary": ("bi", "view", False),
    "cash_reconcile": ("finance", "view", False),
    "pay_submit": ("finance", "submit", False),
    "pay_approve": ("finance", "approve", False),
    "phone_plain": ("crm", "view", False),
    "contact_masked": ("crm", "view", False),
    "contact_export": ("crm", "export", True),
    "audit_view": ("audit", "view", False),
}

# The same column name in another system does not satisfy a source requirement.
PROMISES = {
    "customer.customer_id": Promise("INTEGER", 2),
    "customer.region": Promise("TEXT", 2),
    "customer.phone": Promise("TEXT", 4),
    "customer.email": Promise("TEXT", 3),
    "customer.tier": Promise("TEXT", 2),
    "orders.order_id": Promise("INTEGER", 2),
    "orders.state": Promise("TEXT", 2),
    "orders.service": Promise("TEXT", 1),
    "orders.amount_minor": Promise("INTEGER", 3),
    "service_ticket.case_status": Promise("TEXT", 2),
    "payment.payment_id": Promise("INTEGER", 2),
    "payment.order_id": Promise("INTEGER", 2),
    "payment.bank_account": Promise("TEXT", 4),
    "payment.paid_minor": Promise("INTEGER", 3),
    "payment.stage": Promise("TEXT", 2),
    "audit_event.actor_key": Promise("TEXT", 3),
    "audit_event.action_code": Promise("TEXT", 2),
    "audit_event.time_bucket": Promise("TEXT", 2),
    "audit_event.outcome": Promise("TEXT", 2),
    "customer_masked.phone": Promise("TEXT", 3, "masked", "mask_last4", ("customer.phone",)),
    "order_masked.phone": Promise("TEXT", 3, "masked", "mask_last4", ("order_detail.phone",)),
    "reconciliation.account_tail": Promise(
        "TEXT", 3, "masked", "mask_last4", ("payment.bank_account",)
    ),
    "order_summary_board.region": Promise("TEXT", 2, "aggregate", "group", ("fact_orders.region",)),
    "order_summary_board.order_count": Promise(
        "INTEGER", 2, "aggregate", "count", ("fact_orders.order_id",)
    ),
    "order_summary_board.gross_minor": Promise(
        "INTEGER", 3, "aggregate", "sum", ("fact_orders.amount_minor",)
    ),
    "reconciliation.delta_minor": Promise(
        "INTEGER", 3, "plain", "subtract", ("fact_orders.amount_minor", "payment.paid_minor")
    ),
}


def _copies(target: str, source: str, names: str):
    for spec in names.split():
        name, _, alias = spec.partition(":")
        origin = f"{source}.{name}"
        PROMISES[f"{target}.{alias or name}"] = PROMISES[origin]._replace(
            transform="copy", upstream=(origin,)
        )


_copies("customer_masked", "customer", "customer_id region tier")
_copies("customer_export_file", "customer", "customer_id region phone email")
_copies("order_detail", "orders", "order_id amount_minor state service")
_copies("order_detail", "customer", "region phone")
_copies("order_masked", "order_detail", "order_id region state service")
_copies("order_masked", "service_ticket", "case_status")
_copies("fact_orders", "order_detail", "order_id region amount_minor phone")
_copies("order_export_file", "fact_orders", "order_id region amount_minor phone")
_copies("reconciliation", "fact_orders", "order_id region amount_minor:due_minor")
_copies("reconciliation", "payment", "paid_minor")


def revision() -> str:
    payload = json.dumps([PERMITTED_FIELDS, OPERATIONS, PROMISES], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _inspect(fields: dict, target: str) -> list[dict]:
    """A changed intermediate is relevant even when the endpoint still matches."""
    seen = set()
    todo = [target]
    issues = []
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        actual = fields.get(name)
        expected = PROMISES.get(name)
        shared = {"field": target, "at": name}
        if not expected or not actual or actual.get("complete") is not True:
            issues.append(
                {**shared, "cause": "unverified", "expected": "verified", "actual": "unknown"}
            )
            continue
        for attr, reference in expected._asdict().items():
            value = actual.get(attr)
            if attr == "upstream":
                reference = list(reference)
            if type(value) is not type(reference) or value != reference:
                issues.append({**shared, "cause": attr, "expected": reference, "actual": value})
        todo.extend(expected.upstream)
    return issues


def check_actions(catalog: dict) -> dict:
    """Return policy failures by capability. Extra columns are counted by the ordinary upper bound."""
    fields = {entry["id"]: entry for entry in catalog["fields"]}
    if len(fields) != len(catalog["fields"]):
        raise ValueError("Duplicate field definition")
    results = {}
    for action in catalog["actions"]:
        code = action["id"]
        if code in results:
            raise ValueError("Duplicate action definition")
        issues = []
        if code in PERMITTED_FIELDS:
            asset, names = PERMITTED_FIELDS[code].split(":")
            members = {f"{asset}.{name}" for name in names.split()}
            for attr, expected in zip(
                ("system", "operation", "external", "asset"),
                (*OPERATIONS[code], asset),
                strict=True,
            ):
                actual = action.get(attr)
                if type(actual) is not type(expected) or actual != expected:
                    issues.append(
                        {
                            "field": None,
                            "at": code,
                            "cause": attr,
                            "expected": expected,
                            "actual": actual,
                        }
                    )
            for name in sorted(members.intersection(action["fields"])):
                issues.extend(_inspect(fields, name))
        results[code] = [dict(issue, action=code) for issue in issues]
    return results
