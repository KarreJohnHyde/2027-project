"""Retirement refuses before reading source samples, credentials, network or hardware."""
import json
import sys
from urllib import request
import pytest
from scripts import device_signal_bridge as bridge


@pytest.mark.parametrize("port", ["PRIVATE_SAMPLE_SENTINEL", "SECRET_PORT_SENTINEL"])
def test_retired_bridge_never_opens_transport_or_logs_input(monkeypatch, capsys, port):
    def forbidden(*args, **kwargs):
        pytest.fail("A retired bridge must not open transport")
    class NoInput:
        @property
        def buffer(self):
            pytest.fail("A retired bridge must not read input samples")
    monkeypatch.setattr(sys, "stdin", NoInput())
    monkeypatch.setattr(request, "urlopen", forbidden)
    monkeypatch.setenv("MEDTWIN_DEVICE_BEARER", "SECRET_TOKEN_SENTINEL")
    monkeypatch.setattr(sys, "argv", ["device_signal_bridge.py", "--case-id", "1", "--rate", "10", "--channels", "ECG I:mV", "--serial-port", port])
    assert bridge.main() == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    result = json.loads(captured.err)
    assert result["reason_code"] == "HARDWARE_ACQUISITION_UNSUPPORTED"
    assert result["hardware_opened"] is False and result["raw_signal_logged"] is False
    assert "SENTINEL" not in captured.err
