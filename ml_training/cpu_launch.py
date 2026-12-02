"""Configure strict CPU CLI isolation before importing accelerator frameworks."""
import argparse
import os
import sys


def configure_cpu_environment(argv=None, *, default_device='cpu'):
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument('--device', default=default_device)
    args, _ = parser.parse_known_args(sys.argv[1:] if argv is None else argv)
    if args.device != 'cpu': return False
    if 'torch' in sys.modules and os.environ.get('CUDA_VISIBLE_DEVICES') != '-1':
        raise RuntimeError('CONFIGURE_CPU_DEVICE_MASK_BEFORE_IMPORTING_TORCH_OR_USE_A_FRESH_CLI_PROCESS')
    # An explicit invalid device index is reliable in the observed Windows CUDA
    # environment; an empty value did not prevent runtime initialization.
    os.environ['CUDA_VISIBLE_DEVICES'] = '-1'
    return True
