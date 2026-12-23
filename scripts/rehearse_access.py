"""Check or export a local, read-only review of code-only CSV fixtures."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from accessrisk.review_intake import MAX_REPORT, IntakeError, build_report, encode

SAMPLE = Path(__file__).resolve().parents[1] / "examples/access-review"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage()
        self.exit(2, "参数无效，请使用 --check 或 --input 目录 --output 新文件.json\n")


def main():
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input", type=Path, help="Directory containing four simulation CSV files")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Validate without writing any files")
    mode.add_argument(
        "--output", type=Path, help="New local JSON file. Existing files are never overwritten."
    )
    args = parser.parse_args()
    if args.output is not None and args.input is None:
        parser.error("Missing input")
    try:
        report = build_report(args.input or SAMPLE / "csv")
        data = encode(report)
        if args.output is not None:
            if args.output.suffix != ".json":
                raise IntakeError("输出文件需要 .json 扩展名")
            fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as target:
                target.write(data)
        elif args.input is None:
            with (SAMPLE / "report.json").open("rb") as current:
                if current.read(MAX_REPORT + 1) != data:
                    raise IntakeError("内置报告与模板复算结果不一致")
    except IntakeError as error:
        parser.exit(2, f"{error}\n")
    except FileExistsError:
        parser.exit(2, "输出文件已存在，请指定新文件。\n")
    except OSError:
        parser.exit(2, "本地文件读写失败，请检查目录与权限。\n")
    print(
        json.dumps(
            {
                "ok": True,
                "totals": report["totals"],
                "decisions": report["decisions"],
                "report_sha256": hashlib.sha256(data).hexdigest(),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
