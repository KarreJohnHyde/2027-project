"""Verify the Meta-AI report's local references and archived numbers without running models."""
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/research/META_AI_VALIDATION.json"


def select(obj, dotted):
    for key in dotted.split("."):
        obj = obj[key]
    return obj


def main():
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    workstreams = report["workstreams"]
    if [row["id"] for row in workstreams] != [f"META-{i:02d}" for i in range(1, 15)]:
        raise ValueError("The report must include META-01 through META-14 exactly once.")
    paths, symbols = set(), {}
    for row in workstreams:
        for field in ("sources", "tests", "training", "evaluation", "artifacts"):
            for ref in row[field]:
                name, _, symbol = ref.partition("::")
                path = (ROOT / name).resolve()
                if not path.is_relative_to(ROOT) or not path.is_file():
                    raise ValueError(f"{row['id']} has an unavailable {field} reference: {name}")
                paths.add(name)
                if symbol:
                    if path not in symbols:
                        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
                        symbols[path] = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
                    if symbol not in symbols[path]:
                        raise ValueError(f"{row['id']} refers to a missing top-level symbol: {ref}")
    for entry in report["historical_observations"]:
        if entry["evidence"] not in paths:
            raise ValueError("Historical result is missing from its workstream source references.")
        document = json.loads((ROOT / entry["evidence"]).read_text(encoding="utf-8"))
        interval = select(document, entry["interval_path"])
        bounds = [interval["low"], interval["high"]] if isinstance(interval, dict) else interval
        if select(document, entry["record_path"]) != entry["estimate"] or bounds != entry["ci95"]:
            raise ValueError(f"{entry['component']} historical measurement differs from its source.")
    print(json.dumps({"workstreams": len(workstreams), "verified_files": len(paths),
                      "python_files_with_checked_symbols": len(symbols),
                      "historical_estimates_and_intervals_verified": len(report["historical_observations"])}))


if __name__ == "__main__":
    main()
