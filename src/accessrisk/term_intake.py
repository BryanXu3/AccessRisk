"""Strict local intake of four normalized CSV extracts plus a control file.

The controls are a separate system-of-record assertion, not an authenticity check.
All identifiers are opaque. Do not attempt joins using display names or email.
"""

import csv
import io
import json
import re
from pathlib import Path

from .cross_review import SOURCES
from .term_review import MAX_BYTES, SCHEMA, RosterError, check, identifier, keys, sequence, unique

HEADERS = {
    "people": "id title department job erp board revision confirmed_on complete",
    "odoo": "erp sales finance companies",
    "grafana": "board " + " ".join(SOURCES),
    "tickets": "id owner task start end approved",
}
CONTROL = "accessrisk.exports.v1"


def raw_text(path):
    check(path.is_file() and not path.is_symlink(), "A regular, non-symlink file is required")
    with path.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    check(len(raw) <= MAX_BYTES, "File exceeds 3 MiB")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeError as err:
        raise RosterError("Expected UTF-8 text") from err


def strict_json(path):
    def once(pairs):
        obj = dict(pairs)
        check(len(obj) == len(pairs), "Repeated JSON property")
        return obj

    def reject(_):
        raise RosterError("Non-finite number")

    try:
        return json.loads(raw_text(path), object_pairs_hook=once, parse_constant=reject)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise RosterError("Invalid JSON") from exc


def flag(value):
    check(value in ("0", "1"), "Use explicit 0/1 flags")
    return value == "1"


def read_table(folder, name, meta, expected):
    cols = HEADERS[name].split()
    raw = raw_text(folder / (name + ".csv"))
    reader = csv.reader(io.StringIO(raw, newline=""), strict=True)
    result = {}
    try:
        check(next(reader, []) == ["batch", "as_of", *cols], f"{name}: unexpected header")
        seen = set()
        for line in reader:
            check(len(line) == len(cols) + 2, f"{name}: wrong column count")
            check(line[:2] == [meta["batch"], meta["as_of"]], f"{name}: mixed snapshots")
            check(
                all(v.isprintable() and v == v.strip() and v for v in line), f"{name}: invalid cell"
            )
            key = line[2]
            unique(key, seen)
            check(key in expected, f"{name}: unexpected identifier")
            result[key] = dict(zip(cols, line[2:], strict=True))
    except csv.Error as exc:
        raise RosterError(f"{name}: invalid CSV") from exc
    check(result.keys() == expected, f"{name}: incomplete snapshot")
    return result


def intake(folder: Path):
    """Normalize to the same roster shape for common policy, role and date validation."""
    check(folder.is_dir() and not folder.is_symlink(), "Invalid export folder")
    meta = strict_json(folder / "controls.json")
    keys(meta, "schema batch as_of through jobs tasks expected")
    check(meta["schema"] == CONTROL, "Unknown export format")
    identifier(meta["batch"])
    ids = {name: set() for name in HEADERS}
    controls = sequence(meta["expected"], 100)
    for row in controls:
        keys(row, "id erp board tickets")
        for key, name in (("id", "people"), ("erp", "odoo"), ("board", "grafana")):
            value = identifier(row[key])
            check(value not in ids[name], "Ambiguous identity in controls")
            ids[name].add(value)
        for ticket in sequence(row["tickets"], 16, 0):
            value = identifier(ticket)
            check(value not in ids["tickets"], "Duplicate ticket in controls")
            ids["tickets"].add(value)
    tables = {name: read_table(folder, name, meta, ids[name]) for name in HEADERS}
    roster = {key: meta[key] for key in ("as_of", "through", "jobs", "tasks")}
    people = []
    for row in controls:
        p = dict(tables["people"][row["id"]])
        check(all(p[k] == row[k] for k in ("erp", "board")), "Wrong account owner")
        check(re.fullmatch(r"[1-9][0-9]{0,15}", p["revision"]), "Invalid revision")
        p["revision"] = int(p["revision"])
        p["complete"] = flag(p["complete"])
        erp = tables["odoo"][p["erp"]]
        p["odoo"] = [erp["sales"], erp["finance"], erp["companies"]]
        board = tables["grafana"][p["board"]]
        p["grafana"] = [s for s in SOURCES if flag(board[s])]
        pending = []
        for item in row["tickets"]:
            ticket = tables["tickets"][item]
            pending.append({**ticket, "approved": flag(ticket["approved"])})
        people.append({**p, "tickets": pending})
    # Duplicates and invalid policies still fail in the common forecast validator.
    return {"schema": SCHEMA, **roster, "people": people}


def read_roster(path):
    return intake(path) if path.is_dir() else strict_json(path)
