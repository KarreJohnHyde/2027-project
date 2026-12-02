"""Fetch the three owner-approved NLP corpora from their original publishers (BiomedBERT Phase 1, approval 2026-11-26).

    python scripts/acquire_nlp_corpora.py plan    # HEAD every file: status and size, nothing downloaded
    python scripts/acquire_nlp_corpora.py fetch   # download, record bytes and SHA-256 in receipt.json

Terms, read at the publishers on 26 November 2026:
- NCBI Disease and BC5CDR: NCBI "Public Domain Notice" ("freely available to the public for use"; no restriction on use
  or reproduction). BC5CDR's README asks users to cite four papers.
- BioScope: "publicly available for research purposes" (University of Szeged); no licence named on the page. Its
  radiology-report subcorpus is not in this download (distributed separately by the hospital, "due to licencing issues").

Official test files go to sealed/ and are only hashed here: they stay unread until the one registered held-out evaluation
of a frozen candidate. No publisher hashes exist for these files, so the recorded SHA-256 is a first-seen value, not a
publisher-verified one.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "_derived" / "nlp-corpora"
AGENT = {"User-Agent": "research-corpus-fetch/1.0"}
NCBI_DISEASE = "https://www.ncbi.nlm.nih.gov/CBBresearch/Dogan/DISEASE/"
BC5CDR = "https://ftp.ncbi.nlm.nih.gov/pub/lu/BC5CDR/"
# corpus -> [(url, file name, role)]; role "sealed" = official test split, never opened before the registered evaluation
SOURCES = {
    "ncbi-disease": [(NCBI_DISEASE + "NCBItrainset_corpus.zip", "NCBItrainset_corpus.zip", "train"),
                     (NCBI_DISEASE + "NCBIdevelopset_corpus.zip", "NCBIdevelopset_corpus.zip", "development"),
                     (NCBI_DISEASE + "NCBItestset_corpus.zip", "NCBItestset_corpus.zip", "sealed"),
                     (NCBI_DISEASE + "disclaimer.html", "PUBLIC_DOMAIN_NOTICE.html", "terms")],
    "bc5cdr": [(BC5CDR + "CDR_TrainingSet.PubTator.txt", "CDR_TrainingSet.PubTator.txt", "train"),
               (BC5CDR + "CDR_DevelopmentSet.PubTator.txt", "CDR_DevelopmentSet.PubTator.txt", "development"),
               (BC5CDR + "CDR_TestSet.PubTator.txt", "CDR_TestSet.PubTator.txt", "sealed"),
               (BC5CDR + "README.txt", "README.txt", "terms")],
    # Python's CA bundle cannot verify this host's chain (self-signed certificate in chain); the Windows certificate
    # store can. These two are therefore fetched with PowerShell's Invoke-WebRequest (verification on) and registered
    # with `record bioscope`. Certificate verification is never disabled.
    "bioscope": [("https://rgai.inf.u-szeged.hu/sites/rgai.inf.u-szeged.hu/files/bioscope.zip", "bioscope.zip",
                  "corpus_no_official_split"),
                 ("https://rgai.inf.u-szeged.hu/node/105", "HOMEPAGE.html", "terms")],
}
WINDOWS_TLS = {"bioscope"}


def _target(corpus: str, name: str, role: str) -> Path:
    return ROOT / corpus / ("sealed" if role == "sealed" else "download") / name


def plan() -> None:
    for corpus, items in SOURCES.items():
        for url, name, role in items:
            request = urllib.request.Request(url, method="HEAD", headers=AGENT)
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    size = response.headers.get("Content-Length")
                    print(f"{corpus:13} {role:24} {response.status} {size or '?':>10} bytes  {name}")
            except Exception as error:  # noqa: BLE001 - report and continue
                print(f"{corpus:13} {role:24} ERROR {error}  {name}")


def fetch(selected: list[str]) -> None:
    """Certificate verification stays on; a source that fails it is not fetched."""
    receipt_path = ROOT / "receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else {"files": []}
    receipt["files"] = [item for item in receipt["files"] if item["corpus"] not in selected]
    for corpus in selected:
        for url, name, role in SOURCES[corpus]:
            target = _target(corpus, name, role)
            target.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=300) as response:
                data = response.read()
            temporary = target.with_suffix(target.suffix + ".part")
            temporary.write_bytes(data)
            temporary.replace(target)
            receipt["files"].append({"corpus": corpus, "role": role, "url": url, "file": target.relative_to(ROOT).as_posix(),
                                     "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                                     "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                     "integrity": "FIRST_SEEN_NO_PUBLISHER_HASH"})
            print(f"{corpus:13} {role:24} {len(data):>10} bytes  {name}")
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


def record(selected: list[str]) -> None:
    """Register files already fetched with the Windows certificate store (see WINDOWS_TLS)."""
    receipt_path = ROOT / "receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else {"files": []}
    receipt["files"] = [item for item in receipt["files"] if item["corpus"] not in selected]
    for corpus in selected:
        if corpus not in WINDOWS_TLS:
            raise SystemExit(f"{corpus} is fetched with `fetch`, not recorded")
        for url, name, role in SOURCES[corpus]:
            target = _target(corpus, name, role)
            data = target.read_bytes()
            receipt["files"].append({"corpus": corpus, "role": role, "url": url, "file": target.relative_to(ROOT).as_posix(),
                                     "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                                     "transport": "PowerShell Invoke-WebRequest, Windows certificate store, verification on",
                                     "integrity": "FIRST_SEEN_NO_PUBLISHER_HASH"})
            print(f"{corpus:13} {role:24} {len(data):>10} bytes  {name}")
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("plan", "fetch", "record"))
    parser.add_argument("corpora", nargs="*", choices=list(SOURCES), default=list(SOURCES))
    args = parser.parse_args()
    {"plan": lambda: plan(), "fetch": lambda: fetch(args.corpora), "record": lambda: record(args.corpora)}[args.step]()
