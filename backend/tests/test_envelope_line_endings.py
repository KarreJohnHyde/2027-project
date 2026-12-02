"""Input envelopes are text: git's CRLF/LF checkout conversion must not break them, but a content change must."""

import hashlib
import json

import pytest
from app.config import PROJECT_ROOT
from app.services.model_registry import text_artifact_matches

ENVELOPE = b'{\n  "schema_version": "x",\n  "fields": {"age": [18, 90]}\n}\n'


@pytest.mark.parametrize("registered_over", ["lf", "crlf"])
def test_either_line_ending_form_of_the_same_envelope_is_accepted(registered_over):
    crlf = ENVELOPE.replace(b"\n", b"\r\n")
    registered = hashlib.sha256(ENVELOPE if registered_over == "lf" else crlf).hexdigest()
    assert text_artifact_matches(ENVELOPE, registered)
    assert text_artifact_matches(crlf, registered)


@pytest.mark.parametrize("changed", [
    ENVELOPE.replace(b"90", b"91"),                      # a range edit
    ENVELOPE.replace(b'"age"', b'"agf"'),                # a field rename
    ENVELOPE + b"\n",                                    # even an extra blank line
    ENVELOPE.replace(b"\n", b"\r"),                      # old-Mac line endings are not the same text
])
def test_any_content_change_is_still_refused(changed):
    registered = hashlib.sha256(ENVELOPE.replace(b"\n", b"\r\n")).hexdigest()
    assert not text_artifact_matches(changed, registered)


def test_every_registered_tabular_and_survival_envelope_verifies_on_this_checkout():
    models = json.loads((PROJECT_ROOT / "model_registry/models.json").read_text(encoding="utf-8"))["models"]
    checked = 0
    for model in models:
        bundle = model.get("artifact_bundle") or {}
        if model.get("task") in {"tabular_classification", "survival_prediction"} and bundle.get("input_envelope_sha256"):
            raw = (PROJECT_ROOT / bundle["input_envelope_path"]).read_bytes()
            assert text_artifact_matches(raw, bundle["input_envelope_sha256"]), model["model_id"]
            checked += 1
    assert checked == 11  # nine tabular classifiers and two survival models
