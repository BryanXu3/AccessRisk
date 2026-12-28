"""Rebuild the public page from the checked-in synthetic roster only."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accessrisk.schedule_explanation import explain
from accessrisk.schedule_view import render_samples

EXAMPLE = ROOT / "examples/schedule-review/csv"
PAGE = ROOT / "web/schedule.html"
SAMPLES = (
    ("同等替代", "P001", 2),
    ("必需权限", "P008", 16),
    ("可选权限", "P008", 22),
    ("调整代价", "P008", 31),
    ("改为保留", "P008", 17),
    ("后续排班", "P003", 2),
)


def build():
    examples = {
        name: explain(EXAMPLE, subject, source, as_of="2026-12-13")
        for name, subject, source in SAMPLES
    }
    return render_samples(examples)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check:
        if PAGE.read_bytes() != build():
            raise SystemExit("Schedule page differs from the bundled synthetic examples")
        print("Six scheduled access decisions verified")
    else:
        sys.stdout.buffer.write(build())
