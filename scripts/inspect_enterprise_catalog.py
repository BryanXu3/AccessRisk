"""Inspect the offline synthetic enterprise catalog and its column lineage."""

import argparse
import hashlib
import json

from accessrisk.enterprise_catalog import build_catalog, trace_field


def verify(catalog: dict) -> None:
    """Require the demo's positive cases and its two intentional legacy gaps."""
    scan = catalog["scan"]
    fields = {f["id"]: f for f in catalog["fields"]}
    actions = {a["id"]: a for a in catalog["actions"]}
    if (
        not catalog["synthetic"]
        or (len(catalog["systems"]), scan["assets"], scan["columns"]) != (7, 14, 63)
        or scan["unregistered_assets"]
        or (scan["observed_edges"], scan["verified_edges"]) != (41, 40)
        or scan["drift"] != ["legacy_report.old_memo"]
        or scan["unverified_masks"] != ["legacy_report.phone_hint"]
        or set(scan["verified_masks"])
        != {"customer_masked.phone", "order_masked.phone", "reconciliation.account_tail"}
        or {k for k, f in fields.items() if not f["complete"]}
        != {"legacy_report.old_memo", "legacy_report.phone_hint"}
        or len(actions) != 11
        or {k for k, a in actions.items() if not a["complete"]} != {"legacy_export"}
    ):
        raise ValueError("Demo catalog scan no longer matches its expected coverage")
    if (
        fields["customer.phone"]["level"] != 4
        or fields["order_export_file.phone"]["protection"] != "plain"
        or actions["order_lookup"]["exposure"] != "masked"
        or actions["legacy_export"]["exposure"] != "unknown"
        or set(trace_field(catalog, "customer.phone")["external"])
        != {"order_export", "contact_export", "legacy_export"}
    ):
        raise ValueError("Exposure or masking policy check failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--field", help="Show upstream/downstream IDs for a specific column")
    parser.add_argument("--check", action="store_true", help="Verify the demonstration contract")
    parser.add_argument("--json", action="store_true", help="Print the complete metadata document")
    args = parser.parse_args()
    catalog = build_catalog()
    if args.check:
        verify(catalog)
    payload = json.dumps(catalog, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    if args.json:
        print(payload)
        return
    try:
        trace = trace_field(catalog, args.field or "customer.phone")
    except KeyError:
        parser.error("Unknown field ID")
    report = {
        "synthetic": catalog["synthetic"],
        "sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "scan": catalog["scan"],
        "trace": trace,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
