"""Native MIT-BIH readers and BeatNet compatibility; isolated development CLI.

Run with --development-only --output. New fitting excludes record 201 to protect
the shared 201/202 person, uses development validation only, and requires current
canonical dataset and annotation training rights. Historical helpers remain
unchanged; reference peak positions do not provide end-to-end detector evidence.
"""

from __future__ import annotations

if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
import csv
import hashlib
import io
import json
import random
import zipfile
from pathlib import Path

import numpy as np
import torch
from torch import nn

from ml_training.common import MODEL_CARDS, REPORTS, ROOT, Run, bootstrap_ci, checkpoint_ref, register_model, relative, set_seed

ARCHIVE = Path("C:/MedTwin_Datasets/MIT_BIH/mit-bih-arrhythmia-database-1.0.0.zip")
PREFIX = "mit-bih-arrhythmia-database-1.0.0/"
SEED = 20261024
DS1 = [101, 106, 108, 109, 112, 114, 115, 116, 118, 119, 122, 124, 201, 203, 205, 207, 208, 209, 215, 220, 223, 230]
DS2 = [100, 103, 105, 111, 113, 117, 121, 123, 200, 202, 210, 212, 213, 214, 219, 221, 222, 228, 231, 232, 233, 234]
CLASSES = ["N", "S", "V", "F"]
# MIT annotation codes (wfdb ecgcodes.h) -> AAMI class.
AAMI = {1: "N", 2: "N", 3: "N", 34: "N", 11: "N", 8: "S", 4: "S", 7: "S", 9: "S", 5: "V", 10: "V", 6: "F"}
BEFORE, AFTER = 90, 166
LICENCE = "Open Data Commons Attribution License v1.0"


def read_header(text: str) -> dict:
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    name, signals, frequency, samples = lines[0].split()[:4]
    leads = []
    for line in lines[1:1 + int(signals)]:
        tokens = line.split()
        gain = float(tokens[2].split("(")[0].split("/")[0])
        leads.append({"format": tokens[1], "gain": gain, "baseline": int(tokens[4]), "initial": int(tokens[5]), "checksum": int(tokens[6]),
                      "name": tokens[8] if len(tokens) > 8 else ""})
    return {"record": name, "signals": int(signals), "frequency": float(frequency), "samples": int(samples), "leads": leads}


def read_212(data: bytes, signals: int, samples: int) -> np.ndarray:
    """Format 212: every 3 bytes hold two 12-bit two's-complement samples."""
    raw = np.frombuffer(data, dtype=np.uint8)[: (samples * signals * 3 + 1) // 2]
    triples = raw[: len(raw) // 3 * 3].reshape(-1, 3).astype(np.int32)
    first = triples[:, 0] | ((triples[:, 1] & 0x0F) << 8)
    second = triples[:, 2] | ((triples[:, 1] & 0xF0) << 4)
    values = np.empty(triples.shape[0] * 2, dtype=np.int32)
    values[0::2], values[1::2] = first, second
    values = np.where(values > 2047, values - 4096, values)[: samples * signals]
    return values.reshape(samples, signals)


def read_annotations(data: bytes) -> list[tuple[int, int]]:
    """MIT annotation format: 16-bit little-endian words, code in the top 6 bits, time increment in the lower 10."""
    words = np.frombuffer(data[: len(data) // 2 * 2], dtype="<u2")
    result, time, index = [], 0, 0
    while index < len(words):
        word = int(words[index])
        code, value = word >> 10, word & 0x3FF
        index += 1
        if code == 0 and value == 0:
            break
        if code == 59:  # SKIP: a 32-bit interval follows, high 16 bits first
            time += (int(words[index]) << 16) | int(words[index + 1])
            index += 2
        elif code == 63:  # AUX: value bytes of text follow, padded to an even count
            index += (value + 1) // 2
        elif code in (60, 61, 62):  # NUM, SUB, CHN modify the previous annotation; no time
            continue
        else:
            time += value
            result.append((time, code))
    return result


def load_record(archive: zipfile.ZipFile, number: int) -> dict:
    header = read_header(archive.read(f"{PREFIX}{number}.hea").decode("ascii"))
    if any(lead["format"] != "212" for lead in header["leads"]):
        raise SystemExit(f"record {number}: only format 212 is expected")
    digital = read_212(archive.read(f"{PREFIX}{number}.dat"), header["signals"], header["samples"])
    for column, lead in enumerate(header["leads"]):
        if int(digital[0, column]) != lead["initial"] or int(digital[:, column].astype(np.int64).sum()) % 65536 != lead["checksum"] % 65536:
            raise SystemExit(f"record {number}: signal {lead['name']} fails the header checksum")
    column = next(i for i, lead in enumerate(header["leads"]) if lead["name"] == "MLII")
    lead = header["leads"][column]
    signal = (digital[:, column].astype(np.float32) - lead["baseline"]) / lead["gain"]
    return {"signal": signal, "frequency": header["frequency"], "annotations": read_annotations(archive.read(f"{PREFIX}{number}.atr"))}


def beats(record: dict, number: int) -> list[dict]:
    peaks = [(time, code) for time, code in record["annotations"] if code in AAMI or code in (12, 13, 38)]  # every beat, for RR intervals
    signal, rows = record["signal"], []
    rr = np.diff([time for time, _ in peaks]) / record["frequency"]
    for k in range(1, len(peaks) - 1):
        time, code = peaks[k]
        if code not in AAMI or time - BEFORE < 0 or time + AFTER > len(signal):
            continue
        window = signal[time - BEFORE: time + AFTER]
        centre, spread = np.median(window), np.percentile(window, 95) - np.percentile(window, 5)
        local = rr[max(0, k - 10): k]
        rows.append({"record": number, "time": int(time), "label": AAMI[code], "beat": ((window - centre) / (spread + 1e-6)).astype(np.float32),
                     "rr": np.array([rr[k - 1], rr[k], rr[k - 1] / (local.mean() + 1e-6)], dtype=np.float32)})
    return rows


class BeatNet(nn.Module):
    def __init__(self, classes: int):
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv1d(1, 16, 7, padding=3), nn.BatchNorm1d(16), nn.ReLU(), nn.MaxPool1d(2),
            nn.Conv1d(16, 32, 7, padding=3), nn.BatchNorm1d(32), nn.ReLU(), nn.MaxPool1d(2),
            nn.Conv1d(32, 64, 5, padding=2), nn.BatchNorm1d(64), nn.ReLU(), nn.AdaptiveAvgPool1d(8))
        self.head = nn.Sequential(nn.Linear(64 * 8 + 3, 64), nn.ReLU(), nn.Dropout(0.3), nn.Linear(64, classes))

    def forward(self, beat: torch.Tensor, rr: torch.Tensor) -> torch.Tensor:
        return self.head(torch.cat([self.features(beat.unsqueeze(1)).flatten(1), rr], dim=1))


def tensors(rows: list[dict]) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    return (torch.from_numpy(np.stack([row["beat"] for row in rows])), torch.from_numpy(np.stack([row["rr"] for row in rows])),
            torch.tensor([CLASSES.index(row["label"]) for row in rows]))


def predict(model: nn.Module, beat: torch.Tensor, rr: torch.Tensor) -> np.ndarray:
    model.eval()
    with torch.no_grad():
        return torch.cat([torch.softmax(model(beat[i:i + 2048], rr[i:i + 2048]), 1) for i in range(0, len(beat), 2048)]).numpy()


def class_metrics(y: np.ndarray, guess: np.ndarray) -> dict:
    result, f1s = {}, []
    for index, name in enumerate(CLASSES):
        tp = int(((guess == index) & (y == index)).sum())
        fn = int(((guess != index) & (y == index)).sum())
        fp = int(((guess == index) & (y != index)).sum())
        sensitivity = tp / (tp + fn) if tp + fn else None
        ppv = tp / (tp + fp) if tp + fp else None
        f1 = 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None
        result[name] = {"support": int((y == index).sum()), "sensitivity": sensitivity, "positive_predictive_value": ppv, "f1": f1}
        if f1 is not None and (y == index).any():
            f1s.append(f1)
    return {"per_class": result, "macro_f1": float(np.mean(f1s)), "accuracy": float((guess == y).mean()),
            "confusion_matrix": [[int(((y == t) & (guess == p)).sum()) for p in range(len(CLASSES))] for t in range(len(CLASSES))]}


def main(argv=None) -> int:
    from ml_training.mitbih_development import main as development_main
    return development_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
