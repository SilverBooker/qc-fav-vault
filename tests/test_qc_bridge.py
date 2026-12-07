"""Unit tests for qc-fav-vault QcBridge safety gates and CLI mapping."""

from __future__ import annotations

import json
import subprocess
from unittest.mock import patch

from qc_fav_vault.qc_bridge import QcBridge


def _fake_completed(stdout: str, returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=["qc"], returncode=returncode, stdout=stdout, stderr="")


def test_bridge_has_no_unfav_method() -> None:
    bridge = QcBridge(qc_bin="/fake/qc")
    assert not hasattr(bridge, "unfav")


def test_fav_by_name_and_vote_require_confirmation() -> None:
    bridge = QcBridge(qc_bin="/fake/qc")
    with patch("subprocess.run") as mock_run:
        r1 = bridge.fav_by_name("95652", "动量", confirmed=False)
        r2 = bridge.vote("95652", 3, confirmed=False)
    mock_run.assert_not_called()
    assert r1.ok is False and r1.error_code == "confirmation_required"
    assert r2.ok is False and r2.error_code == "confirmation_required"


def test_fav_by_name_passes_create_confirmed_only_when_requested() -> None:
    bridge = QcBridge(qc_bin="/fake/qc")
    payload = {"ok": True, "data": {"folder": "动量"}, "meta": {}}
    with patch("subprocess.run", return_value=_fake_completed(json.dumps(payload))) as mock_run:
        res = bridge.fav_by_name("95652", "动量", confirmed=True, confirm_create=True)
    assert res.ok is True
    cmd = mock_run.call_args[0][0]
    assert "fav-by-name" in cmd and "--create-confirmed" in cmd


def test_vote_rejects_out_of_range_amount() -> None:
    bridge = QcBridge(qc_bin="/fake/qc")
    with patch("subprocess.run") as mock_run:
        res = bridge.vote("95652", 5, confirmed=True)
    mock_run.assert_not_called()
    assert res.ok is False and res.error_code == "invalid_amount"
