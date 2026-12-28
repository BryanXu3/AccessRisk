# Verify a downloaded joint preview

The static page exports the selected person's synthetic withdrawal trial and recommendation. From the repository root, point the offline [verifier](../../scripts/verify_joint_preview.py) at the downloaded file. Use Python 3.12 or later. No package installation, browser, server or network connection is needed.

```sh
python3.12 -ISB scripts/verify_joint_preview.py joint-preview-S02375.json
python3.12 -ISB scripts/verify_joint_preview.py --check
```

**A passing result means the file is internally consistent with the selected conditions and this fixed synthetic snapshot.** The file is unsigned. It cannot establish the submitter's identity, the original choice, approval or a real access change. Someone can choose different conditions and regenerate matching results. Always compare the employee, selected sources and policy switches with the intended review. A valid preview can describe an unsafe request.

For S02375, selecting sources 1 and 2 together leaves the dashboard exposed through a backup path for 45 of the 60 task days. The three dashboard items then lose 15 days each. The verifier reports **45 newly lost required item-days** and recommends trying G1 alone. An exported JSON file with that result can pass even though the combined withdrawal would interrupt the task.

## What the verifier accepts

- A single nonempty regular UTF-8 JSON file of at most 32 KiB using schema `accessrisk/joint-preview/1`. Direct symbolic links and special files are refused. The largest default-formatted export across the 16,908 source sets and four switch combinations in this version was 17,687 bytes.
- The employee ID, ascending list of selected active local source numbers in `requested.remove`, and two boolean policy switches are the review conditions. The fixed [synthetic roster](../../src/accessrisk/governance_intake.py) is regenerated locally and matched to its pinned input digest. The eligible set must agree with the independent reference. Departures, missing grants, unknown metadata and nonexistent IDs are rejected.
- The Python model recomputes the best subset within the selected sources. A separate [daily calendar](oracle.py) reconstructs item indexes, prior gaps, newly lost coverage, removed excess, lost optional rights and remaining conflicts. Both the requested and recommended claims must match, including every date, item and total. The verifier does not execute the page's JavaScript.
- JSON object field order and whitespace are immaterial. Array order, types and exact fields matter. Duplicate keys at any level, missing or extra fields, non-integer numbers and booleans substituted for counts fail verification.

Exit code 0 means a match, 1 means the input could not be read or verified, and 2 means incorrect command usage. Failures print no file paths or submitted values. `--check` replays seven synthetic examples against canonical JSON hashes captured from the page model. These hashes detect regression in those examples. They provide no signature on an individual download.

Run `.venv/bin/python -B -m pytest -q tests/test_joint_preview.py` for the [parser and replay tests](../../tests/test_joint_preview.py). With Node.js installed, the suite also constructs files from the current JavaScript model and verifies them in Python.
