"""Fresh-process CPU device masking; no medical data or training is involved."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENTRIES = ['ml_training.ecg','ml_training.ecg_fusion','ml_training.ecg_development',
           'ml_training.classify','ml_training.classification_development','ml_training.detect',
           'ml_training.detector_development','ml_training.segment',
           'ml_training.mitbih','ml_training.mitbih_development',
           'ml_training.echo_ef','ml_training.echo_development']


@pytest.mark.parametrize('module', ENTRIES)
def test_cpu_cli_masks_devices_before_framework_import(module):
    script = '''
import contextlib,io,json,os,runpy,sys
module=sys.argv[1];sys.argv=[module,'--help']
with contextlib.redirect_stdout(io.StringIO()):
 try:runpy.run_module(module,run_name='__main__')
 except SystemExit as exc:assert exc.code==0
import torch
from ml_training.common import set_seed
set_seed(11)
p=torch.nn.Parameter(torch.tensor([1.]));optimizer=torch.optim.AdamW([p]);p.square().sum().backward();optimizer.step()
print(json.dumps({'mask':os.environ['CUDA_VISIBLE_DEVICES'],'visible_devices':torch.cuda.device_count(),
                  'cuda_initialised':torch.cuda.is_initialized(),'parameter_device':str(p.device)}))
'''
    result = subprocess.run([sys.executable,'-c',script,module],cwd=ROOT,text=True,capture_output=True,check=True,
                            env={**os.environ,'CUDA_VISIBLE_DEVICES':'0'},timeout=90)
    observed = json.loads(result.stdout.strip().splitlines()[-1])
    assert observed == {'mask':'-1','visible_devices':0,'cuda_initialised':False,'parameter_device':'cpu'}


def test_explicit_cuda_and_library_import_preserve_caller_policy():
    script = '''
import os
from ml_training.cpu_launch import configure_cpu_environment
assert configure_cpu_environment(['--device','cuda']) is False
assert os.environ['CUDA_VISIBLE_DEVICES']=='0'
import ml_training.ecg
assert os.environ['CUDA_VISIBLE_DEVICES']=='0'
'''
    subprocess.run([sys.executable,'-c',script],cwd=ROOT,text=True,capture_output=True,check=True,
                   env={**os.environ,'CUDA_VISIBLE_DEVICES':'0'},timeout=90)
