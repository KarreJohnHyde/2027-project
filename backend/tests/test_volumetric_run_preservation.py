import hashlib
import json
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml_training.volumetric import TrainConfig, main, run_training


def test_cli_smoke_and_explicit_resume_keep_original_records_and_checkpoint_bytes(tmp_path):
    work = tmp_path / "synthetic"
    assert main(["smoke", "--work-dir", str(work)]) == 0
    output = work / "run"; previous = json.loads((output / "execution.json").read_text())
    prior_record = (output / "execution.json").read_bytes()
    prior_checkpoint = (output / "last.pt").read_bytes()
    result = run_training(TrainConfig(manifest_path=work/"manifest.json", output_dir=output, device="cpu", epochs=2,
                         channels=(4, 8), patch_size=(12, 12, 12), patches_per_case=1, torch_threads=1,
                         resume=output/"last.pt", save_predictions=True, allow_synthetic_test_fixture=True))
    assert result["run_id"] == previous["run_id"]
    assert (output/"checkpoint_history"/(hashlib.sha256(prior_checkpoint).hexdigest()+".pt")).read_bytes() == prior_checkpoint
    assert (output/"checkpoint_history"/(hashlib.sha256(prior_record).hexdigest()+".execution.json")).read_bytes() == prior_record
    assert result["prior_execution_sha256"] == hashlib.sha256(prior_record).hexdigest()
    with pytest.raises(ValueError, match="OUTPUT_DIRECTORY_NOT_EMPTY"):
        run_training(TrainConfig(manifest_path=work/"manifest.json", output_dir=output))
