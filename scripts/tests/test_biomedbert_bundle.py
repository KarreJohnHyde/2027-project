"""Acceptance checks for the owner-approved BiomedBERT bundle (approval packet 2026-11-26), before any task training.

Skipped where the bundle has not been acquired. The bundle lives under _derived/ (git-ignored); its receipt pins every
file. These checks show the encoder loads safely and tokenises as expected; they say nothing about extraction accuracy.
"""
import json

import pytest

from scripts import biomedbert_bundle as bundle

pytestmark = pytest.mark.skipif(not (bundle.CONVERTED / "model.safetensors").is_file(),
                                reason="BiomedBERT bundle not acquired on this machine")

PUBLISHER_WEIGHTS_SHA256 = "ad7bbb66376cfd6b2db3447192b034efe016337cbef135c35c411fd61b13c193"
CONVERTED_WEIGHTS_SHA256 = "4f8693eb6b9bf49e41100de1ddd6e58f7d9804a208fc1c03b4d106d034435c95"


@pytest.fixture(scope="module")
def encoder():
    from ml_training.clinical_bert import load_local_backbone

    return load_local_backbone(bundle.CONVERTED)  # refuses missing or mismatched encoder keys


def test_receipt_pins_the_publisher_revision_and_both_weight_files():
    receipt = json.loads(bundle.RECEIPT.read_text(encoding="utf-8"))
    assert receipt["revision"] == bundle.REVISION == "e1354b7a3a09615f6aba48dfad4b7a613eef7062"
    assert receipt["publisher_files"]["pytorch_model.bin"]["sha256"] == PUBLISHER_WEIGHTS_SHA256
    assert receipt["publisher_files"]["pytorch_model.bin"]["integrity"] == "PUBLISHER_LFS_SHA256_MATCHED"
    assert receipt["conversion"]["tensor_by_tensor_equal"] is True
    assert receipt["conversion"]["files"]["model.safetensors"]["sha256"] == CONVERTED_WEIGHTS_SHA256
    bundle.verify()  # re-hashes every file against the receipt


def test_the_project_loader_accepts_the_full_encoder_from_safetensors(encoder):
    model, tokenizer = encoder
    assert model.config.hidden_size == 768 and model.config.num_hidden_layers == 12
    assert tokenizer.is_fast and tokenizer.cls_token_id is not None and tokenizer.sep_token_id is not None


def test_the_uncased_tokenizer_lowercases_and_keeps_source_offsets(encoder):
    _, tokenizer = encoder
    upper = tokenizer("RENAL Cell CARCINOMA", add_special_tokens=False)["input_ids"]
    lower = tokenizer("renal cell carcinoma", add_special_tokens=False)["input_ids"]
    assert upper == lower
    text = "No evidence of hydronephrosis; creatinine 1.4 mg/dL."
    encoded = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)
    pieces = [text[start:end] for start, end in encoded["offset_mapping"]]
    assert all(piece and piece == text[start:end] for piece, (start, end) in zip(pieces, encoded["offset_mapping"]))
    assert "".join(pieces) == text.replace(" ", "")


def test_inference_is_deterministic_on_cpu(encoder):
    import torch

    model, tokenizer = encoder
    ids = torch.tensor([tokenizer("Mild pleural effusion on the left.")["input_ids"]])
    model.eval()
    with torch.no_grad():
        first, second = model(input_ids=ids).last_hidden_state, model(input_ids=ids).last_hidden_state
    assert first.shape == (1, ids.shape[1], 768) and torch.equal(first, second) and torch.isfinite(first).all()
