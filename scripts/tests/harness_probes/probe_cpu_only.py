"""Run by test_verify_harness.py through verify.ps1: the regression suite must not see a GPU."""
import os


def test_the_regression_suite_is_cpu_only():
    import torch

    assert os.environ.get("CUDA_VISIBLE_DEVICES") == "-1"
    assert torch.cuda.is_available() is False