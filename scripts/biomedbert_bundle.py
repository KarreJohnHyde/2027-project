"""Acquire, verify and convert the owner-approved BiomedBERT encoder (docs/research/MEDICAL_BERT_APPROVAL_PACKET_2026-11-26.md).

    python scripts/biomedbert_bundle.py acquire      # download the five pinned files, check sizes and the publisher hash
    python -I scripts/biomedbert_bundle.py convert   # isolated: weights_only load, safetensors copy, tensor-by-tensor check
    python scripts/biomedbert_bundle.py verify       # re-hash everything against the receipt

Only these five files at this one revision are fetched, with no Hugging Face token. The publisher's PyTorch file is kept
in publisher/ and never read by the application; the loader (`ml_training.clinical_bert.load_local_backbone`) reads only
the converted safetensors folder. A matching hash shows the bytes are those the repository published at that revision;
it is not a signature by the publisher.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = "microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext"
REVISION = "e1354b7a3a09615f6aba48dfad4b7a613eef7062"
LICENCE = "MIT (model card and LICENSE.md in the repository)"
# name -> (bytes listed by the publisher's API at REVISION, publisher LFS SHA-256 or None)
FILES = {
    "pytorch_model.bin": (440474434, "ad7bbb66376cfd6b2db3447192b034efe016337cbef135c35c411fd61b13c193"),
    "config.json": (385, None),
    "vocab.txt": (226150, None),
    "tokenizer_config.json": (28, None),
    "LICENSE.md": (1072, None),
}
COPIED = ("config.json", "vocab.txt", "tokenizer_config.json", "LICENSE.md")
ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "_derived" / "models" / f"biomedbert-abstract-fulltext-{REVISION[:7]}"
PUBLISHER, CONVERTED, RECEIPT = BUNDLE / "publisher", BUNDLE / "safetensors", BUNDLE / "receipt.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check_publisher_files() -> dict[str, dict]:
    found = {}
    for name, (size, expected) in FILES.items():
        path = PUBLISHER / name
        if not path.is_file() or path.stat().st_size != size:
            raise SystemExit(f"SIZE_MISMATCH: {name} should be {size} bytes")
        digest = sha256(path)
        if expected and digest != expected:
            raise SystemExit(f"PUBLISHER_HASH_MISMATCH: {name}")
        # Only the weight file has a publisher-listed SHA-256; the small files are checked by size and recorded.
        found[name] = {"bytes": size, "sha256": digest,
                       "integrity": "PUBLISHER_LFS_SHA256_MATCHED" if expected else "SIZE_MATCHED_NO_PUBLISHER_HASH"}
    return found


def acquire() -> None:
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from huggingface_hub import hf_hub_download

    PUBLISHER.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        hf_hub_download(REPO, name, revision=REVISION, local_dir=PUBLISHER, token=False)
    files = _check_publisher_files()
    RECEIPT.write_text(json.dumps({"repository": f"https://huggingface.co/{REPO}", "revision": REVISION, "licence": LICENCE,
                                   "acquired_at": _now(), "publisher_files": files}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(files, indent=2))


def convert() -> None:
    if not sys.flags.isolated:
        raise SystemExit("Run the conversion with `python -I` so no local module can be imported by name.")
    import torch
    from safetensors.torch import load_file, save_file

    _check_publisher_files()
    state = torch.load(PUBLISHER / "pytorch_model.bin", map_location="cpu", weights_only=True)
    if not isinstance(state, dict) or not state or not all(isinstance(v, torch.Tensor) for v in state.values()):
        raise SystemExit("UNEXPECTED_CHECKPOINT_CONTENT: expected a non-empty mapping of tensors")
    # Clone so tied weights (shared storage) are written as separate tensors.
    tensors = {key: value.detach().clone().contiguous() for key, value in state.items()}
    CONVERTED.mkdir(parents=True, exist_ok=True)
    temporary = CONVERTED / "model.safetensors.tmp"
    save_file(tensors, str(temporary), metadata={"format": "pt"})
    reloaded = load_file(str(temporary))
    if reloaded.keys() != state.keys() or not all(torch.equal(reloaded[key], state[key]) for key in state):
        raise SystemExit("CONVERSION_MISMATCH: the safetensors copy differs from the publisher tensors")
    temporary.replace(CONVERTED / "model.safetensors")
    for name in COPIED:
        shutil.copyfile(PUBLISHER / name, CONVERTED / name)
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    receipt["conversion"] = {
        "converted_at": _now(), "loader": "torch.load(weights_only=True) in an isolated interpreter (python -I)",
        "tensors": len(state), "parameters": int(sum(value.numel() for value in state.values())),
        "tensor_by_tensor_equal": True, "torch": torch.__version__,
        "files": {name: {"bytes": (CONVERTED / name).stat().st_size, "sha256": sha256(CONVERTED / name)}
                  for name in ("model.safetensors", *COPIED)},
    }
    RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt["conversion"], indent=2))


def verify() -> None:
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    if _check_publisher_files() != receipt["publisher_files"]:
        raise SystemExit("PUBLISHER_FILES_CHANGED")
    for name, record in receipt["conversion"]["files"].items():
        if sha256(CONVERTED / name) != record["sha256"]:
            raise SystemExit(f"CONVERTED_FILE_CHANGED: {name}")
    print("OK", BUNDLE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("acquire", "convert", "verify"))
    {"acquire": acquire, "convert": convert, "verify": verify}[parser.parse_args().step]()
