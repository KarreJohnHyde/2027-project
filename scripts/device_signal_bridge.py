"""Retired hardware acquisition command; use digital recording uploads instead.

The master directive excludes physical/device acquisition from the canonical
application. This compatibility entry point reads no samples or credentials,
opens no device/network connection and cannot be enabled with an environment flag.
"""
import json
import sys


def main():
    print(json.dumps({"status": "UNSUPPORTED", "reason_code": "HARDWARE_ACQUISITION_UNSUPPORTED",
                      "notice": "Device acquisition is retired. Upload existing digital ECG/EEG recordings for supported review and playback.",
                      "raw_signal_logged": False, "hardware_opened": False}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
