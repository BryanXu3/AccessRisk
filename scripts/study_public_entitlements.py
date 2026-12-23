"""Stream the pinned UCI 216 data. Only aggregate statistics are emitted."""

import argparse
import json

from accessrisk.public_entitlements import ARCHIVE, ROOT, study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--build", action="store_true")
    args = parser.parse_args()
    data = study(ARCHIVE)
    output = ROOT / "web/public-groups-data.js"
    script = (
        "window.PUBLIC_GROUPS = "
        + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        + ";\n"
    )
    if args.build:
        output.write_text(script)
    elif output.read_text() != script:
        raise SystemExit("Published and recomputed aggregates differ")
    focus = next(
        g
        for g in data["grid"]
        if g["group"] == "both" and g["minimum"] == 5 and g["rule"] == "majority"
    )
    print(json.dumps({"source": data["facts"], "focus": focus}, indent=2))


if __name__ == "__main__":
    main()
