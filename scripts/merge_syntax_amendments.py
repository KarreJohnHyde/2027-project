"""Merge the recorded SYNTAX amendments 3, 4 and 5 into the protocol, verbatim, with only decided_in_commit filled in.

    python scripts/merge_syntax_amendments.py --check   # dry run: verify, write nothing
    python scripts/merge_syntax_amendments.py           # after A0 seed 20261122 finished, before A1 starts

The entries are inserted as text before the closing bracket of the protocol's "amendments" array, so every other byte
of the protocol stays the same (re-serialising the whole file would not reproduce it). The result must parse to the old
protocol with exactly these entries appended. Refuses while A0 has not finished (its resume identity includes the
protocol hash) or if any of these amendments is already present.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs/validation/protocols/arcade-syntax-class-imbalance-v1.json"
A0_MODEL = ROOT / "artifacts/development/syntax-imbalance-v1/A0-s20261122/run/model.pt"
PENDING = [  # (file, commit that added it)
    (ROOT / "docs/validation/protocols/pending/arcade-syntax-class-imbalance-v1.amendments-3-4.json",
     "b2fce3ce57009b02777ae2cbe237e03de3ea58fe"),
    (ROOT / "docs/validation/protocols/pending/arcade-syntax-class-imbalance-v1.amendment-5.json",
     "a00dddf110942ac455ee8f9b9baa96c087e48617"),
]


def _entries() -> list[dict]:
    entries = []
    for path, commit in PENDING:
        for entry in json.loads(path.read_text(encoding="utf-8"))["amendments"]:
            if not entry["decided_in_commit"].startswith("<commit that added"):
                raise SystemExit(f"UNEXPECTED_COMMIT_FIELD in {path.name}")
            entries.append({**entry, "decided_in_commit": commit})
    return entries


def _array_close(text: str, key: str = '"amendments"') -> int:
    """Index of the ']' that closes the array following key, skipping brackets inside strings."""
    start = text.index("[", text.index(key))
    depth, in_string, escaped = 0, False, False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            escaped, in_string = (not escaped and char == "\\"), (in_string if escaped or char != '"' else False)
            continue
        if char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
            if depth == 0:
                return index
    raise SystemExit("AMENDMENTS_ARRAY_NOT_CLOSED")


def merged_text() -> tuple[str, str]:
    original = PROTOCOL.read_text(encoding="utf-8")
    before = json.loads(original)
    new = _entries()
    if any(entry in before["amendments"] for entry in new):
        raise SystemExit("ALREADY_MERGED")
    close = _array_close(original)
    head = original[:close].rstrip()
    indent = " " * (len(original[:close]) - len(original[:close].rstrip(" ")))  # indentation before the closing ]
    item_indent = indent + "  "
    block = ",\n".join(item_indent + json.dumps(entry, indent=2, ensure_ascii=False).replace("\n", "\n" + item_indent)
                       for entry in new)
    result = f"{head},\n{block}\n{indent}{original[close:]}"
    after = json.loads(result)
    if after != {**before, "amendments": before["amendments"] + new}:
        raise SystemExit("MERGE_CHANGED_SOMETHING_ELSE")
    if not result.startswith(head) or not result.endswith(original[close:]):
        raise SystemExit("MERGE_TOUCHED_TEXT_OUTSIDE_THE_INSERTION")
    return original, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    original, result = merged_text()
    print(f"amendments: {len(json.loads(original)['amendments'])} -> {len(json.loads(result)['amendments'])}; "
          f"bytes {len(original.encode())} -> {len(result.encode())}")
    if args.check:
        print("CHECK_ONLY: protocol not written")
    else:
        if not A0_MODEL.is_file():
            raise SystemExit("A0_NOT_FINISHED: the protocol hash is part of A0's resume identity")
        PROTOCOL.write_text(result, encoding="utf-8", newline="\n")
        print("MERGED")
