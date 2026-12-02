"""Run generated Phase II NLP and fusion controls on a CPU-only local process."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from ml_training.cpu_launch import configure_cpu_environment


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
SEED = 20261119


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return sha256(encoded(value)).hexdigest()


def nlp_control(torch, directory):
    from transformers import BertConfig, BertModel, BertTokenizer
    from app.services.clinical_nlp_evaluation import SCHEMA_VERSION, evaluate_clinical_nlp
    from app.services.nlp_processor import extract_clinical_statements
    from ml_training.clinical_bert import BertClinicalTagger, Page, fit, load_local_backbone, predict, verify_patient_split

    contexts = (
        ("No evidence of ", ".", "CERTAIN", "NEGATED", "CURRENT"),
        ("History of ", " is noted.", "CERTAIN", "AFFIRMED", "HISTORICAL"),
        ("Possible ", " on this study.", "UNCERTAIN", "AFFIRMED", "CURRENT"),
        ("Rule out ", ".", "HYPOTHETICAL", "AFFIRMED", "CURRENT"),
        ("Findings include ", ".", "CERTAIN", "AFFIRMED", "CURRENT"),
    )
    terms = (("pneumonia", "CONDITION"), ("pleural effusion", "FINDING"),
             ("atelectasis", "FINDING"), ("pneumothorax", "FINDING"))

    def make_page(number, held_out):
        left, right, assertion, negation, temporality = contexts[number % len(contexts)]
        term, label = terms[(number + int(held_out)) % len(terms)]
        banner = "Synthetic comparison note. " if held_out else "Synthetic practice note. "
        prefix = f"{banner}Case {number}. {left}"
        span = {"start": len(prefix), "end": len(prefix) + len(term), "label": label,
                "assertion": assertion, "negation": negation, "temporality": temporality}
        identity = f"{'test' if held_out else 'train'}-{number}"
        return Page(identity, identity, prefix + term + right, (span,))

    train = [make_page(n, False) for n in range(25)]
    test = [make_page(n, True) for n in range(10)]
    verify_patient_split(train, test)
    # A fixed ordering avoids randomized vocabulary ties in the software control.
    tokens = sorted({token for page in train for token in re.findall(r"[a-z0-9]+|[.]", page.text.lower())})
    vocab = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", *tokens]
    tokenizer = BertTokenizer(vocab={token: index for index, token in enumerate(vocab)})
    config = BertConfig(vocab_size=len(tokenizer), hidden_size=32, num_hidden_layers=1, num_attention_heads=2,
                        intermediate_size=48, max_position_embeddings=64, pad_token_id=tokenizer.pad_token_id)
    torch.manual_seed(SEED)
    model = BertClinicalTagger(BertModel(config, add_pooling_layer=False), ("CONDITION", "FINDING"), freeze_encoder=False)
    losses = fit(model, tokenizer, train, epochs=12, max_tokens=32)
    docs = [{"document_id": page.document_id, "character_count": len(page.text),
             "document_sha256": sha256(page.text.encode()).hexdigest()} for page in test]
    gold_spans = [{"document_id": page.document_id, **span} for page in test for span in page.spans]
    rules = [{"document_id": page.document_id, "start": item["entity_start"], "end": item["entity_end"],
              "label": item["category"], "assertion": item["certainty"], "negation": item["negation"],
              "temporality": item["temporality"]}
             for page in test for item in extract_clinical_statements(page.text, [0])]
    bert = [span for page in test for span in predict(model, tokenizer, page, max_tokens=32)]

    def artifact(role, spans):
        return {"schema_version": SCHEMA_VERSION, "artifact_role": role, "documents": docs, "spans": spans}

    gold = encoded(artifact("gold", gold_spans))
    arms = {"document_rules": rules, "tiny_synthetic_bert": bert}
    metrics = {name: evaluate_clinical_nlp(gold, encoded(artifact("prediction", spans)))
               for name, spans in arms.items()}
    bundle = directory / "synthetic-bert-backbone"
    model.backbone.save_pretrained(bundle, safe_serialization=True)
    tokenizer.save_pretrained(bundle)
    heads_path = directory / "synthetic-bert-heads.pt"
    torch.save({"tags": model.tags, "tag": model.tag_head.state_dict(), "context": model.context_heads.state_dict()}, heads_path)
    backbone, reloaded_tokenizer = load_local_backbone(bundle)
    reloaded = BertClinicalTagger(backbone, ("CONDITION", "FINDING"))
    heads = torch.load(heads_path, weights_only=True)
    assert heads["tags"] == reloaded.tags
    reloaded.tag_head.load_state_dict(heads["tag"])
    reloaded.context_heads.load_state_dict(heads["context"])
    assert [span for page in test for span in predict(reloaded, reloaded_tokenizer, page, max_tokens=32)] == bert
    return {"training_pages": len(train), "held_out_pages": len(test), "encoder": "RANDOMLY_INITIALIZED_TINY_BERT",
            "loss_by_epoch": losses, "token_window": 32, "entity_labels": ["CONDITION", "FINDING"],
            "prediction_artifact_sha256": {name: digest(artifact("prediction", spans)) for name, spans in arms.items()},
            "metrics": {name: {"metrics": value["metrics"], "error_counts": value["error_counts"]}
                        for name, value in metrics.items()}}


def fusion_control(torch, directory):
    from app.services.paired_evaluation import Protocol, evaluate
    from ml_training.common import git_revision
    from ml_training.ecg import fit_platt
    from ml_training.fusion_development import fit_scores, predict_scores

    rng = torch.Generator().manual_seed(SEED)
    def cohort(prefix, count):
        targets = torch.arange(count).remainder(2).float()
        signal = (targets * 2 - 1).unsqueeze(1)
        scores = (signal * torch.tensor([1.0, 0.65]) + torch.randn(count, 2, generator=rng)).sigmoid()
        # Independent missingness and an explicitly failed source exercise refusal.
        missing = torch.rand(count, 2, generator=rng) < torch.tensor([0.12, 0.22])
        failed = ~missing & (torch.rand(count, 2, generator=rng) < 0.08)
        patients = [f"{prefix}-{number}" for number in range(count)]
        return patients, targets, scores, missing, failed

    train_ids, train_y, train_scores, train_missing, train_failed = cohort("training", 160)
    cal_ids, cal_y, cal_scores, cal_missing, cal_failed = cohort("calibration", 80)
    test_ids, test_y, test_scores, missing, failed = cohort("test", 72)
    stacker, gated = fit_scores(train_scores, ~(train_missing | train_failed), train_y)
    cal_probabilities, _ = predict_scores(cal_scores, ~(cal_missing | cal_failed), stacker, gated)
    mask = ~(missing | failed)
    probabilities, weights = predict_scores(test_scores, mask, stacker, gated)
    assert torch.equal(weights["IMAGE"] == 0, ~mask[:, 0])
    assert torch.equal(weights["LAB"] == 0, ~mask[:, 1])
    assert torch.allclose(weights["IMAGE"] + weights["LAB"], mask.any(dim=1).float())
    modality_names = ["image", "biomarker"]
    arms = {name: {"modalities": (modality_names[:1] if name == "image" else
                                   modality_names[1:] if name == "lab" else modality_names),
                   "checkpoint_sha256": digest({"synthetic_arm": name, "seed": SEED})}
            for name in probabilities}
    for name, model in (("late_stacker", stacker), ("masked_gate", gated)):
        state = encoded({key: value.tolist() for key, value in model.state_dict().items()})
        (directory / f"synthetic-{name}.json").write_bytes(state)
        arms[name]["checkpoint_sha256"] = sha256(state).hexdigest()
    calibration = {}
    for name, values in cal_probabilities.items():
        accepted = values.isfinite()
        logits = values[accepted].clamp(1e-5, 1 - 1e-5).logit().unsqueeze(1)
        slope, intercept = fit_platt(logits.numpy(), cal_y[accepted, None].numpy())[0]
        test_values = probabilities[name]
        scored = test_values.isfinite()
        raw = test_values[scored]
        calibrated = (slope * raw.clamp(1e-5, 1 - 1e-5).logit() + intercept).sigmoid()
        truth = test_y[scored]
        calibration[name] = {"slope": slope, "intercept": intercept, "calibration_rows": int(accepted.sum()),
                             "held_out_rows": int(scored.sum()), "held_out_brier_raw": (raw - truth).square().mean().item(),
                             "held_out_brier_calibrated": (calibrated - truth).square().mean().item()}
    arms["masked_gate"]["minimum_modalities"] = 1
    rows = []
    for index, patient in enumerate(test_ids):
        sources = [{"modality": name, "patient_id": patient, "evidence_id": f"{patient}:{name}",
                    "sha256": digest([patient, name]), "observed_at": "2026-01-01T00:00:00Z",
                    "quality_status": "FAILED" if failed[index, col] else "PASSED", "applicability_status": "SUPPORTED"}
                   for col, name in enumerate(modality_names) if not missing[index, col]]
        values = {name: (value[index].item() if torch.isfinite(value[index]) else None) for name, value in probabilities.items()}
        used = [name for col, name in enumerate(modality_names) if mask[index, col]]
        rows.append({"sample_id": patient, "patient_id": patient, "target_observed_at": "2026-01-01T06:00:00Z",
                     "prediction_at": "2026-01-01T01:00:00Z", "y_true": int(test_y[index]), "sources": sources,
                     "predictions": values, "prediction_modalities": {"masked_gate": used} if used else {}})
    protocol = Protocol.model_validate({
        "schema_version": "medtwin.paired-benchmark.v1", "evidence_kind": "SYNTHETIC_SOFTWARE_TEST",
        "dataset_id": "phase2-synthetic-two-modality", "dataset_version": "v1",
        "split_manifest_sha256": digest([train_ids, cal_ids, test_ids]), "code_commit": git_revision()["commit"],
        "target": "Generated binary control outcome", "split": "test", "training_patient_ids": train_ids,
        "validation_patient_ids": cal_ids,
        "arms": arms, "rows": rows, "seed": SEED, "bootstrap_resamples": 100,
    })
    result = evaluate(protocol)
    result["synthetic_platt_calibration"] = calibration
    (directory / "synthetic-paired-protocol.json").write_text(protocol.model_dump_json(indent=2), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Fresh local directory under artifacts/")
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "artifacts") or output.is_relative_to(ROOT / "artifacts/training"):
        parser.error("Use a fresh isolated directory under artifacts/.")
    configure_cpu_environment()
    import torch
    torch.set_num_threads(1)
    output.mkdir(parents=True, exist_ok=False)
    result = {
        "schema_version": "medtwin.phase2-software-control.v1", "evidence_type": "SYNTHETIC_SOFTWARE_CONTROL",
        "clinical_validation": False, "real_patient_data_used": False, "seed": SEED,
        "nlp": nlp_control(torch, output), "fusion": fusion_control(torch, output),
        "cuda_initialized": torch.cuda.is_initialized(),
        "source_sha256": {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in (
            "scripts/phase2_software_control.py", "ml_training/clinical_bert.py", "ml_training/fusion_development.py",
            "backend/app/services/fusion_layer.py", "backend/app/services/paired_evaluation.py",
        )},
    }
    (output / "result.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Completed synthetic NLP and fusion controls: {output / 'result.json'}")


if __name__ == "__main__":
    main()
