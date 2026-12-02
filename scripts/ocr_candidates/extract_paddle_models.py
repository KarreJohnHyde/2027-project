"""Extract the three PaddleOCR inference archives with member-path checks (no absolute paths, no parent references)."""
import sys
import tarfile
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r"D:\project\.cache\ocr-candidates\models\paddle")
for archive in sorted((ROOT / "downloads").glob("*_infer.tar")):
    with tarfile.open(archive) as handle:
        members = handle.getmembers()
        unsafe = [m.name for m in members if m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts or m.issym() or m.islnk()]
        if unsafe:
            raise SystemExit(f"{archive.name}: unsafe members {unsafe[:3]}")
        handle.extractall(ROOT, filter="data")
        print(archive.name, "->", sorted({Path(m.name).parts[0] for m in members}), len(members), "members")
