"""Immutable TorchXRayVision release-v1 file identities shared by serving and the offline verifier."""
from __future__ import annotations

import hashlib
from pathlib import Path

WEIGHT_FILES = {
    "classifier": "nih-pc-chex-mimic_ch-google-openi-kaggle-densenet121-d121-tw-lr001-rot45-tr15-sc15-seed0-best.pt",
    "anatomy": "pspnet_chestxray_best_model_4.pth",
    "autoencoder": "nihpcrsnamimic_ch-resnet101-2-ae-test2-elastic-e250.pt",
}
# SHA-256 of the files fetched from the publisher's release (github.com/mlmed/torchxrayvision, tag v1).
WEIGHT_SHA256 = {
    "classifier": "56524913dd16a906422e8d8b66a7a5c46be1d82eb7ac012d8103776f1aa68899",
    "anatomy": "019b167eac6b729fc1bb92bbbc185fc1730aaa65819f4e3fe718186cadc044fc",
    "autoencoder": "877ded430383a2bbce756737b316d76de42defed3079eebf2cce305f7be34df9",
}


def checkpoint_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
